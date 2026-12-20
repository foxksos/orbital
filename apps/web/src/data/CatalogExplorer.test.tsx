import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { CatalogExplorer } from "./CatalogExplorer";
import { exportHref, NO_FILTERS } from "./catalogApi";
import { formatAge, formatNumber } from "./format";

interface Call {
  method: string;
  path: string;
  params: URLSearchParams;
  body: unknown;
}

const SNAPSHOT = {
  id: 3,
  group: "stations",
  downloaded_at: "2026-12-20T10:00:00Z",
  objects: 17,
  epoch_min: "2026-12-19T03:01:34Z",
  epoch_max: "2026-12-19T20:07:01Z",
  fetch_id: 5,
  sha256: "29036231dd9dad0bd6e8fad5f5c4e050a1558d1393ec0bba799abc0419f47ae5",
  url: "https://celestrak.org/NORAD/elements/gp.php?GROUP=stations&FORMAT=csv",
};

const ISS = {
  norad_id: 25544,
  object_name: "ISS (ZARYA)",
  object_id: "1998-067A",
  regime: "LEO",
  perigee_km: 412.76,
  apogee_km: 422.16,
  semimajor_axis_km: 6795.59,
  period_min: 92.908,
  inclination_deg: 51.6317,
  eccentricity: 0.0006919,
  raan_deg: 103.4869,
  arg_pericenter_deg: 144.944,
  mean_anomaly_deg: 215.2005,
  mean_motion: 15.49923112,
  bstar: 0.000074167,
  epoch: "2026-12-19T09:12:58Z",
  epoch_age_days: 1.2,
};

let calls: Call[] = [];
let snapshot: typeof SNAPSHOT | null = null;
let nextDownloadAt: string | null = null;
let tracked = false;
let total = 1;
let refreshAnswer: () => Response = () =>
  Response.json({ created: true, outcome: "downloaded", message: "Space stations: new snapshot 3 with 17 objects", snapshot: SNAPSHOT });

function groups() {
  return {
    auto_refresh: true,
    check_every_s: 300,
    groups: [
      { name: "active", title: "Active satellites", section: "Special interest", tracked: false, snapshot: null, next_download_at: null },
      { name: "stations", title: "Space stations", section: "Special interest", tracked, snapshot, next_download_at: nextDownloadAt },
    ],
  };
}

function stubApi() {
  calls = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (request: Request) => {
      const url = new URL(request.url);
      const text = request.method === "GET" ? "" : await request.clone().text();
      calls.push({ method: request.method, path: url.pathname, params: url.searchParams, body: text ? JSON.parse(text) : null });
      if (url.pathname === "/api/v1/data/groups") return Response.json(groups());
      if (url.pathname === "/api/v1/data/groups/stations/refresh") {
        const answer = refreshAnswer();
        if (answer.ok) snapshot = SNAPSHOT;
        return answer;
      }
      if (url.pathname === "/api/v1/data/groups/stations/tracking") {
        tracked = (JSON.parse(text) as { tracked: boolean }).tracked;
        return Response.json(groups().groups[1]);
      }
      if (url.pathname === "/api/v1/data/satellites") {
        const offset = Number(url.searchParams.get("offset") ?? 0);
        return Response.json({
          snapshot: SNAPSHOT,
          satellites: [{ ...ISS, norad_id: ISS.norad_id + offset }],
          total,
          limit: 50,
          offset,
          regimes: { LEO: 17 },
          model: "GP mean elements for SGP4 (TEME, WGS-72).",
        });
      }
      return new Response("not found", { status: 404 });
    }),
  );
}

function renderExplorer() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <CatalogExplorer />
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  snapshot = null;
  nextDownloadAt = null;
  tracked = false;
  total = 1;
  refreshAnswer = () =>
    Response.json({ created: true, outcome: "downloaded", message: "Space stations: new snapshot 3 with 17 objects", snapshot: SNAPSHOT });
  stubApi();
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("catalog helpers", () => {
  it("formats numbers and ages", () => {
    expect(formatNumber(35786.4)).toBe("35,786");
    expect(formatNumber(null)).toBe("–");
    expect(formatNumber(51.6317, 2)).toBe("51.63");
    expect(formatAge(0.25)).toBe("6.0 h");
    expect(formatAge(3.46)).toBe("3.5 days");
    expect(formatAge(800)).toBe("2.2 years");
    expect(formatAge(-0.096)).toBe("in 2.3 h"); // an epoch ahead of now: a prediction
  });

  it("builds the CSV link from the same query as the table", () => {
    const href = exportHref({
      group: "active",
      filters: { ...NO_FILTERS, regime: "GEO", inclinationMax: "5", maxAgeDays: "x" },
      sort: "perigee",
      order: "desc",
    });
    expect(href).toBe("/api/v1/data/satellites.csv?group=active&regime=GEO&inclination_max=5&sort=perigee&order=desc");
  });
});

describe("CatalogExplorer", () => {
  it("downloads a group that has no snapshot, then lists it with its provenance", async () => {
    renderExplorer();
    fireEvent.change(await screen.findByRole("combobox", { name: "CelesTrak group" }), { target: { value: "stations" } });
    expect(screen.getByTestId("no-snapshot")).toHaveTextContent("No snapshot of Space stations yet");
    fireEvent.click(screen.getByRole("button", { name: "Download" }));
    expect(await screen.findByRole("status")).toHaveTextContent("new snapshot 3 with 17 objects");
    const table = await screen.findByTestId("catalog-table");
    expect(within(table).getByText("ISS (ZARYA)")).toBeInTheDocument();
    expect(within(table).getByText("413")).toBeInTheDocument(); // mean perigee, km
    expect(screen.getByTestId("snapshot-provenance")).toHaveTextContent("download #5 in the log below");
    expect(calls.some((c) => c.method === "POST" && c.path === "/api/v1/data/groups/stations/refresh")).toBe(true);
  });

  it("filters, sorts and pages with the API, and exports what it shows", async () => {
    snapshot = SNAPSHOT;
    total = 120;
    renderExplorer();
    await screen.findByTestId("catalog-table"); // the downloaded group is shown first
    fireEvent.change(screen.getByRole("combobox", { name: "Regime" }), { target: { value: "LEO" } });
    fireEvent.change(screen.getByRole("textbox", { name: "Incl. from °" }), { target: { value: "50" } });
    await waitFor(() =>
      expect(calls.some((c) => c.params.get("regime") === "LEO" && c.params.get("inclination_min") === "50")).toBe(true),
    );
    fireEvent.click(screen.getByRole("button", { name: "Perigee km" }));
    fireEvent.click(await screen.findByRole("button", { name: "Perigee km ↑" }));
    await waitFor(() => expect(calls.some((c) => c.params.get("sort") === "perigee" && c.params.get("order") === "desc")).toBe(true));
    expect(screen.getByRole("link", { name: "Export CSV" }).getAttribute("href")).toBe(
      "/api/v1/data/satellites.csv?group=stations&regime=LEO&inclination_min=50&sort=perigee&order=desc",
    );
    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    await waitFor(() => expect(calls.some((c) => c.params.get("offset") === "50")).toBe(true));
    expect(await screen.findByTestId("catalog-count")).toHaveTextContent("51–51 of 120 objects");
  });

  it("waits for CelesTrak's next update before offering a download", async () => {
    snapshot = SNAPSHOT;
    nextDownloadAt = new Date(Date.now() + 3_600_000).toISOString();
    renderExplorer();
    const button = await screen.findByRole("button", { name: "Download the latest" });
    expect(button).toBeDisabled();
    expect(screen.getByText(/rules allow the next download after/)).toBeInTheDocument();
  });

  it("shows a refusal in the rules' words", async () => {
    refreshAnswer = () =>
      Response.json(
        { detail: [{ type: "source_refused", loc: [], msg: "CelesTrak is paused: HTTP 503; its rules ask for a 15-minute pause" }] },
        { status: 429, headers: { "retry-after": "900" } },
      );
    renderExplorer();
    fireEvent.change(await screen.findByRole("combobox", { name: "CelesTrak group" }), { target: { value: "stations" } });
    fireEvent.click(screen.getByRole("button", { name: "Download" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("15-minute pause");
  });

  it("schedules a group", async () => {
    snapshot = SNAPSHOT;
    renderExplorer();
    fireEvent.click(await screen.findByRole("checkbox", { name: "Refresh on schedule" }));
    await waitFor(() => expect(calls.find((c) => c.method === "PUT")?.body).toEqual({ tracked: true }));
    expect(await screen.findByText(/refreshed on schedule while ORBITAL runs/)).toBeInTheDocument();
  });
});
