import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { AssistantEvent } from "./events";
import { applyEvent, type Turn, useAssistant } from "./store";

const sse = (events: [string, unknown][]) =>
  events.map(([name, data]) => `event: ${name}\ndata: ${JSON.stringify(data)}\n\n`).join("");

const DONE = {
  stop_reason: "end_turn",
  truncated: false,
  model: "claude-opus-5-5",
  fallback: false,
  rounds: 1,
  usage: {
    input_tokens: 1,
    output_tokens: 1,
    cache_creation_input_tokens: 0,
    cache_read_input_tokens: 0,
    requests: 1,
    estimated_cost_usd: 0,
  },
};

function blank(): Turn {
  return { id: 1, question: "q", parts: [], status: "streaming", error: null, done: null };
}

describe("applyEvent", () => {
  it("joins text deltas and orders text, tools and scenes as they arrive", () => {
    const events: AssistantEvent[] = [
      { type: "text", data: { delta: "Let me " } },
      { type: "text", data: { delta: "compute." } },
      { type: "tool_call", data: { id: "t1", name: "hohmann_transfer", arguments: { a: 1 } } },
      {
        type: "tool_result",
        data: { id: "t1", name: "hohmann_transfer", server: "orbital-mcp", ok: true, duration_ms: 3, result: {} },
      },
      { type: "text", data: { delta: "Done." } },
      { type: "done", data: DONE },
    ];
    const turn = events.reduce(applyEvent, blank());
    expect(turn.parts.map((p) => p.kind)).toEqual(["text", "tool", "text"]);
    expect(turn.parts[0]).toEqual({ kind: "text", text: "Let me compute." });
    const tool = turn.parts[1];
    expect(tool?.kind === "tool" && tool.result?.ok).toBe(true);
    expect(turn.status).toBe("done");
  });

  it("marks a turn failed on an error event", () => {
    const turn = applyEvent(blank(), { type: "error", data: { code: "refusal", message: "No." } });
    expect(turn.status).toBe("error");
    expect(turn.error?.code).toBe("refusal");
  });
});

describe("useAssistant", () => {
  beforeEach(() => {
    useAssistant.setState({ open: true, sessionId: null, turns: [], busy: false });
  });
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("streams a turn, keeps the session id and sends it next time", async () => {
    const bodies: unknown[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (_url: string, init?: RequestInit) => {
        bodies.push(JSON.parse(String(init?.body)));
        return new Response(
          sse([
            ["session", { session_id: "session-1" }],
            ["text", { delta: "Hello" }],
            ["done", DONE],
          ]),
        );
      }),
    );
    await useAssistant.getState().send("Hi", { page: "model" });
    const { turns, sessionId, busy } = useAssistant.getState();
    expect(sessionId).toBe("session-1");
    expect(busy).toBe(false);
    expect(turns[0]?.status).toBe("done");
    expect(turns[0]?.parts).toEqual([{ kind: "text", text: "Hello" }]);

    await useAssistant.getState().send("Again");
    expect(bodies).toEqual([
      { message: "Hi", view: { page: "model" } },
      { message: "Again", session_id: "session-1" },
    ]);
  });

  it("flags a stream that ends without done or error", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(sse([["text", { delta: "Half" }]]))));
    await useAssistant.getState().send("Hi");
    expect(useAssistant.getState().turns[0]?.error?.code).toBe("interrupted");
  });

  it("forgets an expired session", async () => {
    useAssistant.setState({ sessionId: "old-session" });
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        Response.json({ detail: [{ type: "session_expired", loc: [], msg: "Expired." }] }, { status: 404 }),
      ),
    );
    await useAssistant.getState().send("Hi");
    const state = useAssistant.getState();
    expect(state.sessionId).toBeNull();
    expect(state.turns[0]?.error).toEqual({ code: "session_expired", message: "Expired." });
  });

  it("stops a streaming answer", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(
        (_url: string, init?: RequestInit) =>
          new Promise<Response>((_resolve, reject) => {
            init?.signal?.addEventListener("abort", () => reject(new DOMException("aborted", "AbortError")));
          }),
      ),
    );
    const pending = useAssistant.getState().send("Hi");
    useAssistant.getState().stop();
    await pending;
    expect(useAssistant.getState().turns[0]?.error?.code).toBe("stopped");
  });

  it("ignores empty questions and questions while busy", async () => {
    const fetchMock = vi.fn();
    vi.stubGlobal("fetch", fetchMock);
    await useAssistant.getState().send("   ");
    useAssistant.setState({ busy: true });
    await useAssistant.getState().send("Hi");
    expect(fetchMock).not.toHaveBeenCalled();
  });
});
