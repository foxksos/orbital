import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { CatalogExplorer } from "./CatalogExplorer";
import { exportHref, NO_FILTERS, reportSpec } from "./catalogApi";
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

function bins(edges: number[], fill: (low: number) => number) {
  return { edges, counts: edges.slice(0, -1).map(fill), below: 0, above: 0, unknown: 0 };
}
const range = (from: number, to: number, step: number) =>
  Array.from({ length: Math.round((to - from) / step) + 1 }, (_, k) => from + k * step);

const STATISTICS = {
  snapshot: SNAPSHOT,
  total: 17,
  regimes: ["LEO", "MEO", "GEO", "HEO", "Other", "Unknown"].map((regime) => ({
    regime,
    count: regime === "LEO" ? 16 : regime === "Unknown" ? 1 : 0,
    definition: `${regime} by definition.`,
  })),
  altitude_low: {
    quantity: "mean altitude",
    unit: "km",
    scale: "linear",
    ...bins(range(100, 2000, 25), (low) => (low === 400 ? 16 : 0)),
    unknown: 1,
  },
  altitude: {
    quantity: "mean altitude",
    unit: "km",
    scale: "log",
    ...bins(range(2, 6, 0.1).map((e) => Number((10 ** e).toFixed(6))), (low) => (low > 390 && low < 400 ? 16 : 0)),
    unknown: 1,
  },
  inclination: {
    quantity: "inclination",
    unit: "deg",
    scale: "linear",
    ...bins(range(0, 180, 2), (low) => (low === 50 ? 17 : 0)),
  },
  median_altitude_km: 417.5,
  stale: 2,
  model: "Mean altitude, (perigee + apogee) / 2.",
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

const SCATTER = {
  snapshot: SNAPSHOT,
  total: 3,
  unknown: 1,
  norad_id: [25544, 48274],
  object_name: ["ISS (ZARYA)", "CSS (TIANHE)"],
  inclination_deg: [51.632, 41.47],
  mean_altitude_km: [417.5, 384.2],
  densest_low: [
    { altitude_min_km: 375, altitude_max_km: 400, inclination_min_deg: 40, inclination_max_deg: 42, count: 1 },
    { altitude_min_km: 400, altitude_max_km: 425, inclination_min_deg: 50, inclination_max_deg: 52, count: 1 },
  ],
  densest_all: [],
  model: "Mean altitude.",
};

function stubApi() {
  calls = [];
  // jsdom has no layout: charts keep their fallback widths.
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      unobserve() {}
      disconnect() {}
    },
  );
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
      if (url.pathname === "/api/v1/data/statistics") return Response.json(STATISTICS);
      if (url.pathname === "/api/v1/data/scatter") return Response.json(SCATTER);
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

  it("counts the population of the same filtered view", async () => {
    snapshot = SNAPSHOT;
    renderExplorer();
    await screen.findByTestId("catalog-table");
    fireEvent.change(screen.getByRole("combobox", { name: "Regime" }), { target: { value: "LEO" } });
    fireEvent.click(screen.getByRole("button", { name: "Population" }));
    expect(await screen.findByTestId("population-summary")).toHaveTextContent(
      "17 objects · median mean altitude 418 km · 2 element sets older than 3 days",
    );
    await waitFor(() =>
      expect(calls.some((c) => c.path === "/api/v1/data/statistics" && c.params.get("regime") === "LEO")).toBe(true),
    );
    // Each chart has a table view with the same numbers.
    const regimes = screen.getByTestId("regime-chart");
    fireEvent.click(within(regimes).getByRole("button", { name: "Table" }));
    expect(within(regimes).getByRole("row", { name: /LEO 16 94.1%/ })).toBeInTheDocument();
    const altitude = screen.getByTestId("altitude-chart");
    expect(altitude).toHaveTextContent("1 objects outside 100–2,000 km are not shown");
    fireEvent.click(within(altitude).getByRole("button", { name: "All" }));
    expect(altitude).toHaveTextContent("both axes on log scales");
    fireEvent.click(within(altitude).getByRole("button", { name: "Table" }));
    expect(within(altitude).getByRole("row", { name: /No mean orbit 1/ })).toBeInTheDocument();
    // Every chart offers its figure, drawn by the API from the same filters.
    const svg = (testId: string) =>
      within(screen.getByTestId(testId)).getByRole("link", { name: "SVG" }).getAttribute("href")!;
    expect(svg("regime-chart")).toBe("/api/v1/data/statistics/figure?group=stations&regime=LEO&chart=regimes&format=svg");
    expect(svg("inclination-chart")).toContain("chart=inclination");
    expect(svg("altitude-chart")).toBe(
      "/api/v1/data/statistics/figure?group=stations&regime=LEO&chart=altitude&scope=all&format=svg",
    );
    // The scatter follows the same altitude range, and lists where objects crowd.
    const scatter = await screen.findByTestId("scatter-chart");
    expect(scatter).toHaveTextContent("every orbit, altitude on a log scale; 1 outside this range or without a mean orbit");
    expect(svg("scatter-chart")).toBe("/api/v1/data/scatter/figure?group=stations&regime=LEO&scope=all&format=svg");
    fireEvent.click(within(scatter).getByRole("button", { name: "Low orbits" }));
    expect(scatter).toHaveTextContent("Outlined: 1 objects at 375–400 km, 40–42°");
    expect(altitude).toHaveTextContent("Low orbits in 25-km bins");
    fireEvent.click(within(scatter).getByRole("button", { name: "Table" }));
    expect(within(scatter).getByRole("row", { name: "400–425 km 50–52° 1 33.3%" })).toBeInTheDocument();
    // Back to the table.
    fireEvent.click(screen.getByRole("button", { name: "Objects" }));
    expect(await screen.findByTestId("catalog-table")).toBeInTheDocument();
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

describe("population reports", () => {
  it("ask for the view's own filters and the snapshot on screen", () => {
    const view = { group: "active", filters: { ...NO_FILTERS, regime: "LEO" as const, inclinationMin: "50", q: " star " }, sort: "epoch" as const, order: "desc" as const };
    expect(JSON.parse(JSON.stringify(reportSpec(view, 3)))).toEqual({
      kind: "population",
      group: "active",
      snapshot: 3,
      regime: "LEO",
      inclination_min: 50,
      q: "star",
    });
  });
});
