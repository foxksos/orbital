import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useView } from "@/sim/view";
import { AssistantPanel } from "./AssistantPanel";
import { AssistantToggle } from "./AssistantToggle";
import { useScene } from "./scene";
import { useAssistant } from "./store";

const navigation = vi.hoisted(() => ({ pathname: "/", push: vi.fn() }));
vi.mock("next/navigation", () => ({
  usePathname: () => navigation.pathname,
  useRouter: () => ({ push: navigation.push }),
}));

const STATUS: { available: boolean; reason: string | null } & Record<string, unknown> = {
  available: true,
  reason: null,
  model: "claude-opus-5-5",
  prompt_version: "orbital-assistant-1",
  tools: ["hohmann_transfer"],
  limits: { max_message_chars: 4000, max_turns_per_session: 40, rate_limit_messages: 6, rate_window_s: 60 },
};

const sse = (events: [string, unknown][]) =>
  events.map(([name, data]) => `event: ${name}\ndata: ${JSON.stringify(data)}\n\n`).join("");

const ANSWER = sse([
  ["session", { session_id: "session-1" }],
  ["tool_call", { id: "t1", name: "hohmann_transfer", arguments: { initial_altitude_km: 300, target_altitude_km: 35786 } }],
  [
    "tool_result",
    {
      id: "t1",
      name: "hohmann_transfer",
      server: "orbital-mcp",
      ok: true,
      duration_ms: 4.2,
      result: { delta_v_total_ms: 3892.6, time_of_flight: "5 h 16 min 30 s" },
    },
  ],
  [
    "scene",
    {
      id: "t2",
      tool: "show_transfer",
      directive: {
        kind: "transfer",
        initial_altitude_km: 300,
        initial_inclination_deg: 0,
        target_altitude_km: 35786,
        target_inclination_deg: 0,
        strategy: "hohmann",
        intermediate_apoapsis_altitude_km: null,
      },
    },
  ],
  ["text", { delta: "It takes **3,892.6 m/s**." }],
  [
    "done",
    {
      stop_reason: "end_turn",
      truncated: false,
      model: "claude-opus-5-5",
      fallback: false,
      rounds: 2,
      usage: {
        input_tokens: 1,
        output_tokens: 1,
        cache_creation_input_tokens: 0,
        cache_read_input_tokens: 0,
        requests: 2,
        estimated_cost_usd: 0,
      },
    },
  ],
]);

function stubApi(status = STATUS) {
  const posts: unknown[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
      if (url.endsWith("/v1/assistant/status")) return Response.json(status);
      posts.push(JSON.parse(String(init?.body)));
      return new Response(ANSWER, { headers: { "content-type": "text/event-stream" } });
    }),
  );
  return posts;
}

function renderPanel(ui: ReactNode = <AssistantPanel />) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>);
}

beforeEach(() => {
  navigation.pathname = "/";
  navigation.push.mockReset();
  useAssistant.setState({ open: true, sessionId: null, turns: [], busy: false });
  useScene.setState({ transferRequest: null, transferOnScreen: null });
  useView.setState({ active: ["iss", "geo", "molniya"], customOrbit: null });
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("AssistantPanel", () => {
  it("is toggled from the top bar", () => {
    useAssistant.setState({ open: false });
    stubApi();
    renderPanel(
      <>
        <AssistantToggle />
        <AssistantPanel />
      </>,
    );
    const toggle = screen.getByRole("button", { name: "Assistant" });
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByRole("complementary", { name: "Assistant" })).toBeNull();
    fireEvent.click(toggle);
    expect(toggle).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByRole("complementary", { name: "Assistant" })).toBeInTheDocument();
  });

  it("answers an example question with the trace and a scene to open", async () => {
    const posts = stubApi();
    renderPanel();
    fireEvent.click(screen.getByRole("button", { name: /300 km orbit to GEO/ }));

    expect(await screen.findByText("3,892.6 m/s")).toBeInTheDocument();
    const card = screen.getByTestId("tool-card");
    expect(within(card).getByText("Hohmann transfer")).toBeInTheDocument();
    expect(within(card).getByText("300 km → 35,786 km, i = 0°")).toBeInTheDocument();
    expect(within(card).getByText("Δv 3,892.6 m/s · 5 h 16 min 30 s")).toBeInTheDocument();
    expect(posts[0]).toMatchObject({ view: { page: "orbits", visible: ["iss", "geo", "molniya"] } });

    fireEvent.click(screen.getByRole("button", { name: "Open in 3D view" }));
    expect(navigation.push).toHaveBeenCalledWith(expect.stringMatching(/^\/transfer\?from=300&.*sel=hohmann$/));
  });

  it("hands a transfer to the workbench when it is on screen", async () => {
    navigation.pathname = "/transfer";
    stubApi();
    renderPanel();
    const input = screen.getByRole("textbox", { name: "Message the assistant" });
    fireEvent.change(input, { target: { value: "Show me" } });
    fireEvent.keyDown(input, { key: "Enter" });
    fireEvent.click(await screen.findByRole("button", { name: "Open in 3D view" }));
    expect(useScene.getState().transferRequest?.scenario).toMatchObject({ toAltitudeKm: 35786, selected: "hohmann" });
    expect(navigation.push).not.toHaveBeenCalled();
  });

  it("keeps Shift+Enter for new lines", () => {
    const posts = stubApi();
    renderPanel();
    const input = screen.getByRole("textbox", { name: "Message the assistant" });
    fireEvent.change(input, { target: { value: "Line one" } });
    fireEvent.keyDown(input, { key: "Enter", shiftKey: true });
    expect(posts).toHaveLength(0);
  });

  it("explains why the assistant is unavailable", async () => {
    stubApi({ ...STATUS, available: false, reason: "No Anthropic credentials on the server." });
    renderPanel();
    expect(await screen.findByText(/No Anthropic credentials on the server/)).toBeInTheDocument();
    expect(screen.queryByRole("textbox", { name: "Message the assistant" })).toBeNull();
  });

  it("shows a failed exchange as not kept", () => {
    useAssistant.setState({
      turns: [
        {
          id: 1,
          question: "Hi",
          parts: [],
          status: "error",
          error: { code: "refusal", message: "Claude declined to answer this." },
          done: null,
        },
      ],
    });
    stubApi();
    renderPanel();
    expect(screen.getByRole("alert")).toHaveTextContent(
      "Claude declined to answer this. This exchange is not part of the conversation.",
    );
  });
});
