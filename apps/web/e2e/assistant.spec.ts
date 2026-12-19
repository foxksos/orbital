import { expect, type Page, test } from "@playwright/test";

/**
 * The assistant panel. The API in these tests has no Anthropic key, so the
 * status call goes to the real API through the proxy, and answers are replayed
 * Server-Sent Events (the stream format is pinned by
 * packages/golden/assistant-stream.sse on both sides).
 */

const EPOCH = "2026-12-18T12:00:00Z";

const sse = (events: [string, unknown][]) =>
  events.map(([name, data]) => `event: ${name}\ndata: ${JSON.stringify(data)}\n\n`).join("");

const DONE = {
  stop_reason: "end_turn",
  truncated: false,
  model: "claude-opus-5-5",
  fallback: false,
  rounds: 2,
  usage: {
    input_tokens: 10,
    output_tokens: 10,
    cache_creation_input_tokens: 0,
    cache_read_input_tokens: 0,
    requests: 2,
    estimated_cost_usd: 0,
  },
};

const ANSWER = sse([
  ["session", { session_id: "e2e-session" }],
  [
    "tool_call",
    {
      id: "t1",
      name: "plane_change_transfer",
      arguments: {
        initial_altitude_km: 300,
        initial_inclination_deg: 28.5,
        target_altitude_km: 35785.863,
        target_inclination_deg: 0,
        strategy: "separate",
      },
    },
  ],
  [
    "tool_result",
    {
      id: "t1",
      name: "plane_change_transfer",
      server: "orbital-mcp",
      ok: true,
      duration_ms: 5,
      result: { delta_v_total_ms: 5406.2, time_of_flight: "5 h 16 min 30 s" },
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
        initial_inclination_deg: 28.5,
        target_altitude_km: 35785.863,
        target_inclination_deg: 0,
        strategy: "plane_change_separate",
        intermediate_apoapsis_altitude_km: null,
      },
    },
  ],
  [
    "scene",
    {
      id: "t3",
      tool: "show_orbit",
      directive: {
        kind: "orbit",
        periapsis_altitude_km: 300,
        apoapsis_altitude_km: 35786,
        inclination_deg: 28.5,
        raan_deg: 0,
        arg_periapsis_deg: 0,
      },
    },
  ],
  ["text", { delta: "A separate plane change needs **5,406.2 m/s**." }],
  ["done", DONE],
]);

async function replayAssistant(page: Page) {
  await page.route("**/api/v1/assistant/status", (route) =>
    route.fulfill({
      json: {
        available: true,
        reason: null,
        model: "claude-opus-5-5",
        prompt_version: "orbital-assistant-1",
        tools: ["plane_change_transfer", "show_orbit", "show_transfer"],
        limits: { max_message_chars: 4000, max_turns_per_session: 40, rate_limit_messages: 6, rate_window_s: 60 },
      },
    }),
  );
  await page.route("**/api/v1/assistant/messages", (route) =>
    route.fulfill({ status: 200, contentType: "text/event-stream", body: ANSWER }),
  );
}

test("the real API reports the assistant's status through the proxy", async ({ request }) => {
  const response = await request.get("/api/v1/assistant/status");
  expect(response.ok()).toBe(true);
  const status = await response.json();
  expect(typeof status.available).toBe("boolean");
  expect(status.model).toBe("claude-opus-5-5");
  expect(status.tools).toContain("compare_transfers");
  expect(status.tools).not.toContain("propagate_orbit_j2");
});

test("without a key on the server, the panel says why", async ({ page, request }) => {
  const status = await (await request.get("/api/v1/assistant/status")).json();
  test.skip(status.available, "this API has credentials");
  await page.goto("/model");
  await page.getByRole("button", { name: "Assistant" }).click();
  await expect(page.getByRole("complementary", { name: "Assistant" })).toContainText("ANTHROPIC_API_KEY");
  await expect(page.getByRole("textbox", { name: "Message the assistant" })).toHaveCount(0);
});

test("a streamed answer shows its trace and drives both 3D views", async ({ page }) => {
  await replayAssistant(page);
  await page.goto(`/transfer?epoch=${EPOCH}`);
  await expect(page.getByTestId("selected-total")).toHaveText("4,256.0 m/s");

  await page.getByRole("button", { name: "Assistant" }).click();
  const panel = page.getByRole("complementary", { name: "Assistant" });
  await panel.getByRole("textbox", { name: "Message the assistant" }).fill("And with a separate plane change?");
  await page.keyboard.press("Enter");

  await expect(panel.getByText("5,406.2 m/s").first()).toBeVisible();
  const card = panel.getByTestId("tool-card");
  await expect(card).toContainText("Plane-change transfer");
  await expect(card).toContainText("Δv 5,406.2 m/s · 5 h 16 min 30 s");

  // The workbench on screen takes the scenario over.
  await panel.getByTestId("scene-card").first().getByRole("button", { name: "Open in 3D view" }).click();
  await expect(page.getByTestId("selected-total")).toHaveText("5,406.2 m/s");
  await expect(page).toHaveURL(/sel=plane-separate/);

  // The orbit opens in the orbit viewer; the conversation stays.
  await panel.getByTestId("scene-card").nth(1).getByRole("button", { name: "Open in 3D view" }).click();
  await expect(page).toHaveURL(/\/$/);
  await expect(page.getByRole("checkbox", { name: /Assistant orbit/ })).toBeChecked();
  await expect(page.getByRole("checkbox", { name: /ISS-like/ })).not.toBeChecked();
  await expect(page.getByTestId("orbit-period")).toHaveText("10.55 h");
  await expect(page.getByRole("complementary", { name: "Assistant" }).getByTestId("assistant-turn")).toHaveCount(1);
});
