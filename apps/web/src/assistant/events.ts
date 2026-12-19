/**
 * The assistant's Server-Sent Events, as `POST /api/v1/assistant/messages`
 * streams them (services/api/src/orbital/api/assistant.py documents each).
 * OpenAPI cannot describe an event stream, so these types are written by hand;
 * events.test.ts checks them against a stream recorded from the API tests.
 */
import type { components } from "@/lib/api/schema";

export type ViewContext = NonNullable<components["schemas"]["AssistantMessage"]["view"]>;

export interface OrbitDirective {
  kind: "orbit";
  periapsis_altitude_km: number;
  apoapsis_altitude_km: number;
  inclination_deg: number;
  raan_deg: number;
  arg_periapsis_deg: number;
}

export type TransferStrategy =
  | "hohmann"
  | "plane_change_separate"
  | "plane_change_combined"
  | "bi_elliptic";

export interface TransferDirective {
  kind: "transfer";
  initial_altitude_km: number;
  initial_inclination_deg: number;
  target_altitude_km: number;
  target_inclination_deg: number;
  strategy: TransferStrategy;
  intermediate_apoapsis_altitude_km: number | null;
}

export type SceneDirective = OrbitDirective | TransferDirective;

export interface ToolResult {
  id: string;
  name: string;
  server: string;
  ok: boolean;
  duration_ms: number;
  result?: unknown;
  error?: string;
}

export interface Usage {
  input_tokens: number;
  output_tokens: number;
  cache_creation_input_tokens: number;
  cache_read_input_tokens: number;
  requests: number;
  estimated_cost_usd: number;
}

export interface Done {
  stop_reason: string;
  truncated: boolean;
  model: string;
  fallback: boolean;
  rounds: number;
  usage: Usage;
}

export type AssistantEvent =
  | { type: "session"; data: { session_id: string } }
  | { type: "text"; data: { delta: string } }
  | { type: "tool_call"; data: { id: string; name: string; arguments: unknown } }
  | { type: "tool_result"; data: ToolResult }
  | { type: "scene"; data: { id: string; tool: string; directive: SceneDirective } }
  | { type: "done"; data: Done }
  | { type: "error"; data: { code: string; message: string } };

const KNOWN = new Set(["session", "text", "tool_call", "tool_result", "scene", "done", "error"]);

/**
 * An incremental SSE parser: feed it decoded text chunks as they arrive (an
 * event may span chunks); it calls `onEvent` for each complete event.
 * Comments (keep-alives), unknown event names and malformed data are skipped.
 */
export function createSseParser(onEvent: (event: AssistantEvent) => void) {
  let buffer = "";
  const dispatch = (block: string) => {
    let name = "message";
    const data: string[] = [];
    for (const line of block.split("\n")) {
      if (line === "" || line.startsWith(":")) continue;
      const colon = line.indexOf(":");
      const field = colon === -1 ? line : line.slice(0, colon);
      const value = colon === -1 ? "" : line.slice(colon + 1).replace(/^ /, "");
      if (field === "event") name = value;
      else if (field === "data") data.push(value);
    }
    if (!KNOWN.has(name) || data.length === 0) return;
    try {
      onEvent({ type: name, data: JSON.parse(data.join("\n")) } as AssistantEvent);
    } catch {
      // A malformed event is dropped; the stream goes on.
    }
  };
  return {
    push(chunk: string) {
      buffer += chunk.replace(/\r\n?/g, "\n");
      let end = buffer.indexOf("\n\n");
      while (end !== -1) {
        dispatch(buffer.slice(0, end));
        buffer = buffer.slice(end + 2);
        end = buffer.indexOf("\n\n");
      }
    },
    /** Dispatch whatever is left when the stream ends. */
    end() {
      if (buffer.trim() !== "") dispatch(buffer);
      buffer = "";
    },
  };
}

/** A refusal the API answered before streaming (`{"detail": [{type, msg}]}`). */
export class AssistantRequestError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    readonly retryAfterS: number | null = null,
  ) {
    super(message);
    this.name = "AssistantRequestError";
  }
}

export interface MessageBody {
  session_id?: string;
  message: string;
  view?: ViewContext;
}

/** Send one message and call `onEvent` for each streamed event until the stream ends. */
export async function streamMessage(
  body: MessageBody,
  onEvent: (event: AssistantEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  const response = await fetch("/api/v1/assistant/messages", {
    method: "POST",
    headers: { "content-type": "application/json", accept: "text/event-stream" },
    body: JSON.stringify(body),
    signal,
  });
  if (!response.ok || response.body === null) {
    let code = "http_error";
    let message = `The assistant answered with HTTP ${response.status}.`;
    try {
      const problem = (await response.json()) as { detail?: { type?: string; msg?: string }[] | string };
      const first = Array.isArray(problem.detail) ? problem.detail[0] : undefined;
      if (first?.type) code = first.type;
      if (first?.msg) message = first.msg;
      else if (typeof problem.detail === "string") message = problem.detail;
    } catch {
      // Not JSON (for example the proxy's own error page): keep the generic message.
    }
    const retry = Number(response.headers.get("retry-after"));
    throw new AssistantRequestError(response.status, code, message, Number.isFinite(retry) && retry > 0 ? retry : null);
  }
  const parser = createSseParser(onEvent);
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    parser.push(value);
  }
  parser.end();
}
