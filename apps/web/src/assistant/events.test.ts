import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { afterEach, describe, expect, it, vi } from "vitest";
import { type AssistantEvent, AssistantRequestError, createSseParser, streamMessage } from "./events";

/** One turn recorded from the API (services/api/tests/test_assistant_contract.py). */
const RECORDED = readFileSync(resolve(process.cwd(), "../../packages/golden/assistant-stream.sse"), "utf-8");

function parseAll(chunks: string[]): AssistantEvent[] {
  const events: AssistantEvent[] = [];
  const parser = createSseParser((e) => events.push(e));
  chunks.forEach((c) => parser.push(c));
  parser.end();
  return events;
}

function streamResponse(body: string, chunkSize = 7): Response {
  const bytes = new TextEncoder().encode(body);
  const stream = new ReadableStream<Uint8Array>({
    start(controller) {
      for (let i = 0; i < bytes.length; i += chunkSize) controller.enqueue(bytes.slice(i, i + chunkSize));
      controller.close();
    },
  });
  return new Response(stream, { headers: { "content-type": "text/event-stream" } });
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("SSE parser", () => {
  it("reads the API's recorded stream with the hand-written types", () => {
    const events = parseAll([RECORDED]);
    expect(events.map((e) => e.type)).toEqual([
      "session",
      "tool_call",
      "tool_result",
      "tool_call",
      "tool_result",
      "scene",
      "text",
      "text",
      "done",
    ]);
    const result = events.find((e) => e.type === "tool_result");
    expect(result?.type === "tool_result" && (result.data.result as { delta_v_total_ms: number }).delta_v_total_ms).toBe(
      3892.6,
    );
    const scene = events.find((e) => e.type === "scene");
    expect(scene?.type === "scene" && scene.data.directive.kind).toBe("transfer");
    const done = events.at(-1);
    expect(done?.type === "done" && done.data.usage.requests).toBe(2);
  });

  it("gives the same events however the bytes are split", () => {
    const whole = parseAll([RECORDED]);
    const pieces = RECORDED.match(/[\s\S]{1,5}/g) ?? [];
    expect(parseAll(pieces)).toEqual(whole);
  });

  it("skips comments, unknown events and malformed data; accepts CRLF", () => {
    const events = parseAll([
      ": keep-alive\r\n\r\n",
      "event: mystery\r\ndata: {}\r\n\r\n",
      "event: text\ndata: {not json\n\n",
      'event: text\r\ndata: {"delta":"ok"}\r\n\r\n',
    ]);
    expect(events).toEqual([{ type: "text", data: { delta: "ok" } }]);
  });

  it("dispatches a final event without its blank line at the end", () => {
    expect(parseAll(['event: text\ndata: {"delta":"x"}'])).toHaveLength(1);
  });
});

describe("streamMessage", () => {
  it("posts the message and streams events as they arrive", async () => {
    const fetchMock = vi.fn<(url: string, init?: RequestInit) => Promise<Response>>(async () =>
      streamResponse(RECORDED),
    );
    vi.stubGlobal("fetch", fetchMock);
    const events: AssistantEvent[] = [];
    await streamMessage({ message: "Hi", session_id: "abc12345" }, (e) => events.push(e));
    expect(events).toHaveLength(9);
    const [url, init] = fetchMock.mock.calls[0]!;
    expect(url).toBe("/api/v1/assistant/messages");
    expect(init?.method).toBe("POST");
    expect(JSON.parse(String(init?.body))).toEqual({ message: "Hi", session_id: "abc12345" });
  });

  it("turns an API refusal into an AssistantRequestError", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        Response.json(
          { detail: [{ type: "rate_limited", loc: [], msg: "Too many messages; wait a moment." }] },
          { status: 429, headers: { "retry-after": "12" } },
        ),
      ),
    );
    const error = await streamMessage({ message: "Hi" }, () => {}).catch((e: unknown) => e);
    expect(error).toBeInstanceOf(AssistantRequestError);
    expect(error).toMatchObject({ status: 429, code: "rate_limited", retryAfterS: 12 });
  });

  it("keeps a generic message when the error body is not JSON", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("Bad gateway", { status: 502 })));
    const error = await streamMessage({ message: "Hi" }, () => {}).catch((e: unknown) => e);
    expect(error).toMatchObject({ code: "http_error", message: "The assistant answered with HTTP 502." });
  });
});
