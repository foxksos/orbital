import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { DataSources } from "./DataSources";

const RULES = {
  min_interval_s: 2,
  fresh_for_s: 7200,
  stop_statuses: [301, 403, 404],
  stop_for_s: 7200,
  server_error_pause_s: 900,
  max_errors: 10,
  error_window_s: 7200,
};

function source(overrides: Record<string, unknown> = {}) {
  return {
    name: "celestrak",
    title: "CelesTrak",
    provides: "General perturbations (GP) orbital data.",
    hosts: ["celestrak.org"],
    rules: RULES,
    license: "Public data; credit CelesTrak.",
    citation: "CelesTrak (celestrak.org)",
    rules_url: "https://celestrak.org/usage-policy.php",
    notes: "Request FORMAT=csv.",
    state: { status: "ready", last_request_at: null, paused_until: null, paused_reason: null, recent_errors: 0 },
    ...overrides,
  };
}

function stubApi(sources: unknown[], fetches: { fetches: unknown[]; total: number }) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (request: Request) => {
      const path = new URL(request.url).pathname;
      if (path === "/api/v1/sources") return Response.json({ sources });
      if (path === "/api/v1/fetches") return Response.json(fetches);
      if (path === "/api/v1/data/groups") {
        return Response.json({
          auto_refresh: true,
          check_every_s: 300,
          groups: [{ name: "active", title: "Active satellites", section: "Special interest", tracked: false, snapshot: null, next_download_at: null }],
        });
      }
      return new Response("not found", { status: 404 });
    }),
  );
}

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <DataSources />
    </QueryClientProvider>,
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("DataSources", () => {
  it("shows each source's rules in words, and an empty log", async () => {
    stubApi([source()], { fetches: [], total: 0 });
    renderPage();
    const card = await screen.findByRole("region", { name: "CelesTrak" });
    expect(within(card).getByText("Ready")).toBeInTheDocument();
    expect(within(card).getByText("At most one request every 2 s.")).toBeInTheDocument();
    expect(
      within(card).getByText("A URL fetched less than 2 h ago is served from the local copy."),
    ).toBeInTheDocument();
    expect(within(card).getByText("HTTP 301, 403, 404 is not retried for 2 h.")).toBeInTheDocument();
    expect(within(card).getByRole("link", { name: /rules/ })).toHaveAttribute(
      "href",
      "https://celestrak.org/usage-policy.php",
    );
    expect(await screen.findByTestId("empty-log")).toHaveTextContent("No downloads yet");
  });

  it("says when a source is paused, and why", async () => {
    stubApi(
      [
        source({
          state: {
            status: "paused",
            last_request_at: "2027-01-15T08:00:00Z",
            paused_until: "2027-01-15T08:15:00Z",
            paused_reason: "HTTP 503; its rules ask for a 15-minute pause",
            recent_errors: 1,
          },
        }),
      ],
      { fetches: [], total: 0 },
    );
    renderPage();
    expect(await screen.findByRole("status")).toHaveTextContent(
      "Paused until 2027-01-15 08:15:00 UTC: HTTP 503; its rules ask for a 15-minute pause",
    );
  });

  it("lists the download log with outcomes, sizes and checksums", async () => {
    stubApi([source()], {
      total: 2,
      fetches: [
        {
          id: 2,
          source: "celestrak",
          url: "https://celestrak.org/NORAD/elements/gp.php?GROUP=STATIONS&FORMAT=csv",
          requested_at: "2027-01-15T08:00:05Z",
          outcome: "cached",
          http_status: null,
          bytes: 48_210,
          sha256: "0123456789abcdef0123",
          content_type: "text/csv",
          license: "Public data",
          detail: "fetched less than 2 h ago",
        },
        {
          id: 1,
          source: "celestrak",
          url: "https://celestrak.org/NORAD/elements/gp.php?GROUP=GPS-OPS&FORMAT=csv",
          requested_at: "2027-01-15T08:00:00Z",
          outcome: "http_error",
          http_status: 403,
          bytes: null,
          sha256: null,
          content_type: null,
          license: "Public data",
          detail: "Data is updated once every 2 hours.",
        },
      ],
    });
    renderPage();
    const log = await screen.findByTestId("download-log");
    const rows = within(log).getAllByRole("row");
    expect(rows[1]).toHaveTextContent("Served locally");
    expect(rows[1]).toHaveTextContent("48.2 kB");
    expect(rows[1]).toHaveTextContent("0123456789ab");
    expect(rows[2]).toHaveTextContent("HTTP error (403)");
    expect(rows[2]).toHaveTextContent("Data is updated once every 2 hours.");
  });

  it("explains an unreachable API", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("bad gateway", { status: 502 })));
    renderPage();
    expect(await screen.findByText(/data sources need the ORBITAL API/)).toBeInTheDocument();
  });
});
