"use client";

import { useQuery } from "@tanstack/react-query";
import { usePathname, useRouter } from "next/navigation";
import { type FormEvent, type KeyboardEvent, useEffect, useRef, useState } from "react";
import { createApiClient } from "@/lib/api/client";
import { useView } from "@/sim/view";
import { scenarioToSearch } from "@/transfer/scenario";
import type { SceneDirective } from "./events";
import { Markdown } from "./Markdown";
import { currentView, describeDirective, directiveOrbit, directiveScenario, useScene } from "./scene";
import { type Part, type Turn, useAssistant } from "./store";
import { argumentSummary, resultSummary, toolTitle } from "./summaries";
import styles from "./Assistant.module.css";

export const PANEL_ID = "assistant-panel";

const EXAMPLES = [
  "How much Δv does it take to go from a 300 km orbit to GEO?",
  "From a 300 km orbit, is a bi-elliptic transfer to lunar distance cheaper than Hohmann?",
  "What is the period of a 200 × 35,786 km transfer orbit?",
  "Why does combining the plane change with the apoapsis burn save Δv?",
];

function useAssistantStatus() {
  return useQuery({
    queryKey: ["assistant-status"],
    queryFn: async () => {
      const { data, error } = await createApiClient().GET("/v1/assistant/status");
      if (error || !data) throw new Error("status unavailable");
      return data;
    },
    staleTime: 60_000,
    retry: 1,
  });
}

/** The view the user has on screen, to send with a message. */
function useCurrentView() {
  const pathname = usePathname();
  const transfer = useScene((s) => s.transferOnScreen);
  const active = useView((s) => s.active);
  const custom = useView((s) => s.customOrbit);
  return () => currentView(pathname, transfer, { active, custom });
}

export function AssistantPanel() {
  const open = useAssistant((s) => s.open);
  if (!open) return null;
  return <Panel />;
}

function Panel() {
  const { turns, busy, setOpen, reset } = useAssistant();
  const status = useAssistantStatus();
  const unavailable = status.data && !status.data.available ? status.data.reason : null;

  return (
    <aside id={PANEL_ID} className={styles.panel} aria-label="Assistant">
      <header className={styles.header}>
        <div>
          <h2 className={styles.title}>Assistant</h2>
          <p className={styles.subtitle}>Claude, with ORBITAL&apos;s calculation tools</p>
        </div>
        <div className={styles.headerActions}>
          <button type="button" className={styles.ghost} onClick={reset} disabled={turns.length === 0}>
            New chat
          </button>
          <button type="button" className={styles.close} onClick={() => setOpen(false)} aria-label="Close the assistant">
            ×
          </button>
        </div>
      </header>
      <Conversation turns={turns} busy={busy} />
      {unavailable ? (
        <p className={styles.unavailable} role="status">
          The assistant is not available on this server. {unavailable}
        </p>
      ) : (
        <Composer maxLength={status.data?.limits.max_message_chars ?? 4_000} />
      )}
    </aside>
  );
}

function Conversation({ turns, busy }: { turns: Turn[]; busy: boolean }) {
  const end = useRef<HTMLDivElement>(null);
  const send = useAssistant((s) => s.send);
  const view = useCurrentView();
  const last = turns.at(-1);
  const progress = last ? `${last.id}:${last.parts.length}:${last.status}:${JSON.stringify(last.parts.at(-1))?.length}` : "";

  useEffect(() => {
    end.current?.scrollIntoView?.({ block: "end" });
  }, [progress]);

  if (turns.length === 0) {
    return (
      <div className={styles.conversation}>
        <div className={styles.intro}>
          <p>
            Ask about orbits, transfers and Δv budgets. Every number in an answer comes from
            ORBITAL&apos;s calculation tools, and each call is listed under the answer so you can check it.
          </p>
          <p className={styles.examplesLabel}>Try:</p>
          <ul className={styles.examples}>
            {EXAMPLES.map((example) => (
              <li key={example}>
                <button type="button" onClick={() => void send(example, view())} disabled={busy}>
                  {example}
                </button>
              </li>
            ))}
          </ul>
        </div>
      </div>
    );
  }

  return (
    <div className={styles.conversation} aria-live="polite" aria-busy={busy}>
      {turns.map((turn) => (
        <TurnView key={turn.id} turn={turn} />
      ))}
      <div ref={end} />
    </div>
  );
}

function TurnView({ turn }: { turn: Turn }) {
  const waiting =
    turn.status === "streaming" &&
    (turn.parts.length === 0 || turn.parts.at(-1)?.kind !== "text");
  return (
    <article className={styles.turn} data-testid="assistant-turn">
      <p className={styles.question}>{turn.question}</p>
      <div className={styles.answer}>
        {turn.parts.map((part, index) => (
          <PartView key={index} part={part} />
        ))}
        {waiting && (
          <p className={styles.thinking} role="status">
            <span className={styles.pulse} aria-hidden="true" />
            {turn.parts.some((p) => p.kind === "tool" && p.result === null) ? "Calculating…" : "Thinking…"}
          </p>
        )}
        {turn.error && (
          <p className={styles.error} role="alert">
            {turn.error.message}{" "}
            <span className={styles.errorNote}>This exchange is not part of the conversation.</span>
          </p>
        )}
        {turn.done?.truncated && <p className={styles.note}>The answer was cut off at its length limit.</p>}
        {turn.done?.fallback && (
          <p className={styles.note}>Answered by {turn.done.model} after a refusal fallback.</p>
        )}
      </div>
    </article>
  );
}

function PartView({ part }: { part: Part }) {
  if (part.kind === "text") return <Markdown text={part.text} />;
  if (part.kind === "tool") return <ToolCard part={part} />;
  return <SceneCard directive={part.directive} />;
}

function ToolCard({ part }: { part: Extract<Part, { kind: "tool" }> }) {
  const { result } = part;
  const state = result === null ? "running" : result.ok ? "ok" : "error";
  const label = { running: "Running", ok: "Done", error: "Error" }[state];
  return (
    <details className={styles.tool} data-state={state} data-testid="tool-card">
      <summary>
        <span className={styles.toolGlyph} data-state={state} aria-hidden="true" />
        <span className="visually-hidden">{label}: </span>
        <span className={styles.toolTitle}>{toolTitle(part.name)}</span>
        <span className={styles.toolArgs}>{argumentSummary(part.name, part.arguments)}</span>
        {result && <span className={styles.toolResult}>{resultSummary(part.name, result)}</span>}
      </summary>
      <div className={styles.toolDetails}>
        <p className={styles.toolMeta}>
          <code>{part.name}</code>
          {result && ` · ${result.server} · ${result.duration_ms.toFixed(0)} ms`}
        </p>
        <h3>Arguments</h3>
        <pre>{JSON.stringify(part.arguments, null, 2)}</pre>
        {result && (
          <>
            <h3>{result.ok ? "Result" : "Error"}</h3>
            <pre>{result.ok ? JSON.stringify(result.result, null, 2) : result.error}</pre>
          </>
        )}
      </div>
    </details>
  );
}

function SceneCard({ directive }: { directive: SceneDirective }) {
  const router = useRouter();
  const pathname = usePathname();
  const open = () => {
    if (directive.kind === "transfer") {
      const scenario = directiveScenario(directive);
      // On the workbench, hand the scenario over; elsewhere, open it from the URL.
      if (pathname.startsWith("/transfer")) useScene.getState().requestTransfer(scenario);
      else router.push(`/transfer${scenarioToSearch(scenario)}`);
    } else {
      useView.getState().showCustomOrbit(directiveOrbit(directive));
      if (pathname !== "/") router.push("/");
    }
  };
  return (
    <div className={styles.scene} data-testid="scene-card">
      <span>{describeDirective(directive)}</span>
      <button type="button" className={styles.primary} onClick={open}>
        Open in 3D view
      </button>
    </div>
  );
}

function Composer({ maxLength }: { maxLength: number }) {
  const { busy, send, stop } = useAssistant();
  const view = useCurrentView();
  const [draft, setDraft] = useState("");
  const input = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    input.current?.focus();
  }, []);

  const submit = (event?: FormEvent) => {
    event?.preventDefault();
    if (busy || !draft.trim()) return;
    void send(draft, view());
    setDraft("");
  };
  const onKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) submit(event);
  };

  return (
    <form className={styles.composer} onSubmit={submit}>
      <textarea
        ref={input}
        aria-label="Message the assistant"
        placeholder="Ask about an orbit or a transfer…"
        rows={2}
        maxLength={maxLength}
        value={draft}
        onChange={(event) => setDraft(event.target.value)}
        onKeyDown={onKeyDown}
      />
      {busy ? (
        <button type="button" className={styles.ghost} onClick={stop}>
          Stop
        </button>
      ) : (
        <button type="submit" className={styles.primary} disabled={!draft.trim()}>
          Send
        </button>
      )}
    </form>
  );
}
