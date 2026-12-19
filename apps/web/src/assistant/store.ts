/**
 * The conversation in the browser: turns as they stream, the session id and
 * the panel's open state. Module-level, so it survives client-side navigation
 * between pages (a reload starts a new conversation).
 */
import { create } from "zustand";
import {
  type AssistantEvent,
  AssistantRequestError,
  type Done,
  type MessageBody,
  type SceneDirective,
  type ToolResult,
  type ViewContext,
  streamMessage,
} from "./events";

export type Part =
  | { kind: "text"; text: string }
  | { kind: "tool"; id: string; name: string; arguments: unknown; result: ToolResult | null }
  | { kind: "scene"; id: string; directive: SceneDirective };

export interface Turn {
  id: number;
  question: string;
  parts: Part[];
  status: "streaming" | "done" | "error";
  error: { code: string; message: string } | null;
  done: Done | null;
}

/** Applies one streamed event to a turn (pure; exported for tests). */
export function applyEvent(turn: Turn, event: AssistantEvent): Turn {
  switch (event.type) {
    case "text": {
      const last = turn.parts.at(-1);
      if (last?.kind === "text") {
        return { ...turn, parts: [...turn.parts.slice(0, -1), { kind: "text", text: last.text + event.data.delta }] };
      }
      return { ...turn, parts: [...turn.parts, { kind: "text", text: event.data.delta }] };
    }
    case "tool_call":
      return {
        ...turn,
        parts: [...turn.parts, { kind: "tool", id: event.data.id, name: event.data.name, arguments: event.data.arguments, result: null }],
      };
    case "tool_result":
      return {
        ...turn,
        parts: turn.parts.map((p) => (p.kind === "tool" && p.id === event.data.id ? { ...p, result: event.data } : p)),
      };
    case "scene":
      return { ...turn, parts: [...turn.parts, { kind: "scene", id: event.data.id, directive: event.data.directive }] };
    case "done":
      return { ...turn, status: "done", done: event.data };
    case "error":
      return { ...turn, status: "error", error: event.data };
    default:
      return turn;
  }
}

interface AssistantState {
  open: boolean;
  sessionId: string | null;
  turns: Turn[];
  busy: boolean;
  setOpen(open: boolean): void;
  send(question: string, view?: ViewContext): Promise<void>;
  stop(): void;
  reset(): void;
}

let controller: AbortController | null = null;
let nextId = 1;

export const useAssistant = create<AssistantState>()((set, get) => {
  const update = (id: number, change: (turn: Turn) => Turn) =>
    set((s) => ({ turns: s.turns.map((t) => (t.id === id ? change(t) : t)) }));

  return {
    open: false,
    sessionId: null,
    turns: [],
    busy: false,
    setOpen: (open) => set({ open }),

    async send(question, view) {
      const text = question.trim();
      if (!text || get().busy) return;
      const id = nextId++;
      const turn: Turn = { id, question: text, parts: [], status: "streaming", error: null, done: null };
      set((s) => ({ turns: [...s.turns, turn], busy: true }));
      controller = new AbortController();
      const body: MessageBody = { message: text, ...(view ? { view } : {}) };
      const sessionId = get().sessionId;
      if (sessionId) body.session_id = sessionId;
      try {
        await streamMessage(
          body,
          (event) => {
            if (event.type === "session") set({ sessionId: event.data.session_id });
            else update(id, (t) => applyEvent(t, event));
          },
          controller.signal,
        );
        // A stream that ends without done or error was cut off.
        update(id, (t) =>
          t.status === "streaming"
            ? { ...t, status: "error", error: { code: "interrupted", message: "The connection was interrupted." } }
            : t,
        );
      } catch (error) {
        let failure = { code: "network", message: "ORBITAL could not reach the assistant." };
        if (error instanceof DOMException && error.name === "AbortError") {
          failure = { code: "stopped", message: "Stopped." };
        } else if (error instanceof AssistantRequestError) {
          failure = { code: error.code, message: error.message };
          if (error.code === "session_expired") set({ sessionId: null });
        }
        update(id, (t) => ({ ...t, status: "error", error: failure }));
      } finally {
        controller = null;
        set({ busy: false });
      }
    },

    stop() {
      controller?.abort();
    },

    reset() {
      controller?.abort();
      set({ sessionId: null, turns: [] });
    },
  };
});
