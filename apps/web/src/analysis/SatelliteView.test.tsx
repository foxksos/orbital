import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { formatAzimuth, formatLatLon, formatSeconds, splitAtAntimeridian } from "./api";
import { formatClock, formatDegPerDay, formatSigned } from "./Drift";
import { utcFromLocalField } from "./Transfer";
import { runsBySafety } from "./TransferChart";
import SatelliteView from "./SatelliteView";

const SNAPSHOT = {
  id: 1,
  group: "stations",
  downloaded_at: "2026-12-20T10:00:00Z",
  objects: 17,
  epoch_min: null,
  epoch_max: null,
  fetch_id: 4,
  sha256: "ab".repeat(32),
  url: "https://celestrak.org/NORAD/elements/gp.php?GROUP=stations&FORMAT=csv",
};

const ELEMENT_SET = {
  norad_id: 25544,
  object_name: "ISS (ZARYA)",
  object_id: "1998-067A",
  regime: "LEO",
  epoch: "2026-12-19T09:12:58Z",
  perigee_km: 412.8,
  apogee_km: 422.2,
  inclination_deg: 51.63,
  period_min: 92.9,
  snapshot: SNAPSHOT,
};

const MODEL = {
  propagator: "SGP4 (sgp4 2.27, Vallado's implementation), WGS-72, TEME",
  frames: "TEME → ITRS by GMST (IAU 1982) and polar motion",
  earth_orientation: "IERS finals2000A from astropy-iers-data 0.2026.12.14",
  accuracy: "SGP4 is accurate to about 1 km at the element set's epoch.",
};

let calls: { path: string; params: URLSearchParams }[] = [];

/** The figure link (SVG) of the chart with this test id, as a parsed URL. */
function figureOf(testId: string): URL {
  const href = within(screen.getByTestId(testId)).getByRole("link", { name: "SVG" }).getAttribute("href")!;
  return new URL(href, "http://orbital.test");
}
let stateStatus = 200;
let transferEmpty = false;
let reported: unknown = null;
let reportRefused = false;
let transferRefused = false;

function stubApi() {
  calls = [];
  // jsdom has no layout: the map keeps its fallback width.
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
      calls.push({ path: url.pathname, params: url.searchParams });
      if (url.pathname.endsWith("/library/papers")) {
        const paper = { id: 7, title: "Report #3", authors: ["Vallado, D.", "Crawford, P."], year: 2006, tags: [] };
        return Response.json({ papers: [paper], total: 1, limit: 8, offset: 0 });
      }
      if (url.pathname.endsWith("/reports")) {
        reported = await request.json();
        if (reportRefused) {
          return Response.json({ detail: [{ type: "report_refused", loc: [], msg: "There is no paper 7 in the library." }] }, { status: 422 });
        }
        return new Response("zip", { headers: { "content-disposition": 'attachment; filename="orbital-report-25544.zip"' } });
      }
      if (url.pathname.endsWith("/state")) {
        if (stateStatus !== 200) {
          return Response.json(
            { detail: [{ type: "no_element_set", loc: [], msg: "There is no element set for 25544 in the catalog: download a group holding it." }] },
            { status: stateStatus },
          );
        }
        return Response.json({
          element_set: ELEMENT_SET,
          at: "2026-12-20T12:00:00Z",
          age_days: 1.12,
          teme: { r_km: [1, 2, 3], v_km_s: [1, 2, 3] },
          gcrs: { r_km: [1, 2, 3], v_km_s: [1, 2, 3] },
          ground: { time: "2026-12-20T12:00:00Z", lat_deg: 39.57, lon_deg: -41.15, height_km: 434.0 },
          speed_km_s: 7.649,
          model: MODEL,
        });
      }
      if (url.pathname.endsWith("/track")) {
        return Response.json({
          element_set: ELEMENT_SET,
          start: "2026-12-20T10:27:00Z",
          step_s: 31,
          points: [
            { time: "2026-12-20T11:58:00Z", lat_deg: 10, lon_deg: 170, height_km: 420 },
            { time: "2026-12-20T12:00:00Z", lat_deg: 12, lon_deg: 178, height_km: 420 },
            { time: "2026-12-20T12:02:00Z", lat_deg: 14, lon_deg: -174, height_km: 421 },
          ],
          model: MODEL,
        });
      }
      if (url.pathname.endsWith("/drift")) {
        return Response.json({
          element_set: ELEMENT_SET,
          mean_elements: { semi_major_axis_km: 6795.6, eccentricity: 0.0007, inclination_deg: 51.63, raan_deg: 103.49, arg_perigee_deg: 144.94 },
          j2: {
            raan_deg_per_day: -4.954,
            arg_perigee_deg_per_day: 3.697,
            mean_motion_deg_per_day: 5578.1,
            kepler_mean_motion_deg_per_day: 5575.0,
            nodal_cycle_days: 72.67,
            apsidal_cycle_days: 97.38,
          },
          sgp4: { raan_deg_per_day: -4.9566, arg_perigee_deg_per_day: 3.69, deep_space: false },
          sun: {
            sun_deg_per_day: 0.98565,
            sun_synchronous_inclination_deg: 97.09,
            sun_synchronous: false,
            mltan_hours: 0.88,
            mltan_drift_min_per_day: -23.77,
          },
          curves: {
            inclination_deg: Array.from({ length: 181 }, (_, i) => i),
            raan_deg_per_day: Array.from({ length: 181 }, (_, i) => -7.98 * Math.cos((i * Math.PI) / 180)),
            arg_perigee_deg_per_day: Array.from({ length: 181 }, (_, i) => 3.99 * (5 * Math.cos((i * Math.PI) / 180) ** 2 - 1)),
          },
          critical_inclination_deg: 63.43,
          notes: ["Rates of mean elements."],
          model: MODEL,
        });
      }
      if (url.pathname.endsWith("/transfer") && transferRefused) {
        return Response.json({ detail: [{ type: "no_element_set", loc: [], msg: "There is no element set for 99." }] }, { status: 404 });
      }
      if (url.pathname.endsWith("/transfer") && transferEmpty) {
        return Response.json({
          from_element_set: ELEMENT_SET,
          to_element_set: { ...ELEMENT_SET, norad_id: 48274, object_name: "CSS (TIANHE)" },
          depart: url.searchParams.get("depart"),
          prograde: true,
          points: [],
          failed: 96,
          best: null,
          notes: [],
          model: MODEL,
        });
      }
      if (url.pathname.endsWith("/transfer")) {
        const point = (tof: number, dv: number, safe = true) => ({
          tof_s: tof,
          arrival: new Date(Date.parse("2026-12-20T12:00:00Z") + tof * 1000).toISOString(),
          delta_v_ms: dv,
          delta_v1_ms: dv * 0.4,
          delta_v2_ms: dv * 0.6,
          revolutions: tof > 6000 ? 1 : 0,
          branch: tof > 6000 ? "low" : "direct",
          transfer_angle_deg: 120,
          min_altitude_km: safe ? 380 : 40,
          safe,
        });
        return Response.json({
          from_element_set: ELEMENT_SET,
          to_element_set: { ...ELEMENT_SET, norad_id: 48274, object_name: "CSS (TIANHE)" },
          depart: "2026-12-20T12:00:00Z",
          prograde: true,
          points: [point(1800, 20000, false), point(3600, 13000), point(7800, 12491), point(9000, 14000)],
          failed: 0,
          best: point(7800, 12491),
          notes: ["Two-body arcs between SGP4 positions."],
          model: MODEL,
        });
      }
      if (url.pathname.endsWith("/passes")) {
        return Response.json({
          element_set: ELEMENT_SET,
          station: { lat_deg: Number(url.searchParams.get("lat")), lon_deg: Number(url.searchParams.get("lon")), height_m: 46 },
          start: "2026-12-20T12:00:00Z",
          days: 2,
          min_elevation_deg: 10,
          passes: [
            {
              rise: "2026-12-21T03:13:35Z",
              rise_azimuth_deg: 192,
              culmination: "2026-12-21T03:16:06Z",
              max_elevation_deg: 19.6,
              culmination_azimuth_deg: 144,
              range_at_culmination_km: 1043,
              set: "2026-12-21T03:18:36Z",
              set_azimuth_deg: 95,
              duration_s: 301,
              age_days: 4.2,
            },
          ],
          notes: ["Elevations are geometric: refraction lifts objects near the horizon by about 0.5°."],
          model: MODEL,
        });
      }
      return Response.json({ status: "ok" });
    }),
  );
}

function renderView(norad = 25544) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <SatelliteView norad={norad} />
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  stateStatus = 200;
  transferEmpty = false;
  reported = null;
  transferRefused = false;
  reportRefused = false;
  window.localStorage.clear();
  stubApi();
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("analysis helpers", () => {
  it("formats directions, coordinates and durations", () => {
    expect(formatAzimuth(144)).toBe("144° SE");
    expect(formatAzimuth(359)).toBe("359° N");
    expect(formatAzimuth(null)).toBe("–");
    expect(formatLatLon(-0.0015, "lon")).toBe("0.00° W");
    expect(formatLatLon(51.4779, "lat")).toBe("51.48° N");
    expect(formatSeconds(403)).toBe("6 min 43 s");
    expect(formatSeconds(42)).toBe("42 s");
  });

  it("splits a track where it crosses the antimeridian", () => {
    const runs = splitAtAntimeridian([{ lon_deg: 170 }, { lon_deg: 178 }, { lon_deg: -174 }, { lon_deg: -160 }]);
    expect(runs.map((r) => r.length)).toEqual([2, 2]);
  });
});

describe("drift formats", () => {
  it("writes rates and local times", () => {
    expect(formatDegPerDay(-4.95664)).toBe("−4.957 °/day");
    expect(formatDegPerDay(0.018804)).toBe("0.0188 °/day");
    expect(formatSigned(-0.004, 1)).toBe("0.0");
    expect(formatSigned(-23.77, 1)).toBe("−23.8");
    expect(formatClock(22.5)).toBe("22:30");
    expect(formatClock(34.5)).toBe("10:30");
    expect(formatClock(23.9999)).toBe("00:00");
    expect(formatClock(-0.5)).toBe("23:30");
  });
});

describe("transfer helpers", () => {
  it("reads a datetime-local field as UTC", () => {
    expect(utcFromLocalField("2026-12-20T12:00")).toBe("2026-12-20T12:00:00.000Z");
    expect(utcFromLocalField("")).toBeNull();
    expect(utcFromLocalField("soon")).toBeNull();
  });

  it("splits the sweep where arcs stop or start being flyable, sharing the boundary point", () => {
    const p = (tof: number, safe: boolean) => ({ tof_s: tof, safe }) as Parameters<typeof runsBySafety>[0][number];
    const runs = runsBySafety([p(1, false), p(2, false), p(3, true), p(4, true), p(5, false)]);
    expect(runs.map((r) => [r.safe, r.points.map((q) => q.tof_s)])).toEqual([
      [false, [1, 2]],
      [true, [2, 3, 4]],
      [false, [4, 5]],
    ]);
  });
});

describe("SatelliteView", () => {
  it("shows where the satellite is, which element set says so, and its ground track", async () => {
    renderView();
    expect(await screen.findByRole("heading", { name: "ISS (ZARYA)" })).toBeInTheDocument();
    expect(screen.getByTestId("element-set")).toHaveTextContent("snapshot 1 of stations (download #4)");
    expect(screen.getByRole("link", { name: "Show in the 3D view" })).toHaveAttribute("href", "/?sats=25544");
    const position = screen.getByTestId("position");
    expect(position).toHaveTextContent("39.57° N");
    expect(position).toHaveTextContent("41.15° W");
    expect(position).toHaveTextContent("434.0 km");
    expect(await screen.findByTestId("ground-track")).toBeInTheDocument();
    const track = calls.find((c) => c.path.endsWith("/track"))!;
    expect(Number(track.params.get("minutes"))).toBeCloseTo(3 * 92.9, 5); // the last orbit and the next two
    expect(screen.getByTestId("model")).toHaveTextContent("astropy-iers-data");
    // The map's figure is drawn for the same window, marked at the same moment.
    const map = figureOf("ground-track-chart");
    expect(map.pathname).toBe("/api/v1/analysis/satellites/25544/track/figure");
    expect(map.searchParams.get("chart")).toBe("map");
    expect(map.searchParams.get("start")).toBe(track.params.get("start"));
    expect(map.searchParams.get("minutes")).toBe(track.params.get("minutes"));
    expect(map.searchParams.get("step_s")).toBe(track.params.get("step_s"));
    expect(map.searchParams.get("now")).toBe("2026-12-20T12:00:00Z");
    expect(map.searchParams.get("format")).toBe("svg");
    // Its height over time: a time series, with the extremes named and a table view.
    const height = screen.getByTestId("height-chart");
    expect(height).toHaveTextContent("lowest 420.0 km");
    expect(height).toHaveTextContent("highest 421.0 km");
    expect(figureOf("height-chart").searchParams.get("chart")).toBe("height");
    fireEvent.click(within(height).getByRole("button", { name: "Table" }));
    expect(within(height).getAllByRole("row")).toHaveLength(4);
  });

  it("shows how the orbit turns under J2, beside SGP4's own rates", async () => {
    renderView();
    const rates = await screen.findByTestId("drift-rates");
    expect(within(rates).getByRole("row", { name: /Ascending node/ })).toHaveTextContent("−4.954 °/day−4.957 °/day72.7 days");
    expect(within(rates).getByRole("row", { name: /Perigee/ })).toHaveTextContent("3.697 °/day3.690 °/day97.4 days");
    const sun = screen.getByTestId("drift-sun");
    expect(sun).toHaveTextContent("↑ 00:53 · ↓ 12:53");
    expect(sun).toHaveTextContent("−23.8 min/day");
    expect(sun).toHaveTextContent("i = 97.09°");
    expect(screen.getByTestId("drift")).toHaveTextContent("through every hour in 61 days");
    // The rates against inclination, this orbit and the sun-synchronous rate marked.
    const chart = screen.getByTestId("drift-chart");
    expect(chart).toHaveTextContent("this orbit, 51.63°");
    expect(chart).toHaveTextContent("sun-synchronous, 0.9857 °/day");
    expect(figureOf("drift-chart").pathname).toBe("/api/v1/analysis/satellites/25544/drift/figure");
    fireEvent.click(within(chart).getByRole("button", { name: "Table" }));
    expect(within(chart).getAllByRole("row")).toHaveLength(38); // every 5°, and the header
    expect(within(chart).getByRole("row", { name: /^90°/ })).toHaveTextContent("90°0.0000 °/day−3.990 °/day");
  });

  it("finds the cheapest transfer to another satellite over a range of flight times", async () => {
    renderView();
    const form = await screen.findByRole("form", { name: "Transfer" });
    fireEvent.click(within(form).getByRole("button", { name: "Compute" }));
    expect(await screen.findByText("The target is a NORAD catalog number.")).toBeInTheDocument();
    fireEvent.change(within(form).getByLabelText("To NORAD"), { target: { value: "25544" } });
    fireEvent.click(within(form).getByRole("button", { name: "Compute" }));
    expect(await screen.findByText("Choose another satellite to transfer to.")).toBeInTheDocument();

    fireEvent.change(within(form).getByLabelText("To NORAD"), { target: { value: "48274" } });
    fireEvent.change(within(form).getByLabelText("Leave (UTC)"), { target: { value: "2026-12-20T12:00" } });
    fireEvent.change(within(form).getByLabelText("Flight from min"), { target: { value: "30" } });
    fireEvent.change(within(form).getByLabelText("to min"), { target: { value: "150" } });
    fireEvent.click(within(form).getByRole("button", { name: "Compute" }));
    const best = await screen.findByTestId("transfer-best");
    expect(best).toHaveTextContent("To CSS (TIANHE): least Δv 12,491.0 m/s (4,996.4 m/s leaving, 7,494.6 m/s arriving)");
    expect(best).toHaveTextContent("1 whole turn first (low path), lowest point 380 km");
    const request = calls.find((c) => c.path.endsWith("/transfer"))!;
    expect(request.params.get("to")).toBe("48274");
    expect(request.params.get("depart")).toBe("2026-12-20T12:00:00.000Z");
    expect(request.params.get("tof_min_s")).toBe("1800");
    expect(request.params.get("tof_max_s")).toBe("9000");
    // The chart's table carries every flight time, the unflyable one marked.
    const chart = screen.getByTestId("transfer-chart");
    fireEvent.click(within(chart).getByRole("button", { name: "Table" }));
    expect(within(chart).getAllByRole("row")).toHaveLength(5);
    expect(within(chart).getByRole("row", { name: /40 km \(atmosphere\)/ })).toBeInTheDocument();
    // Its figure asks the same question.
    const figure = figureOf("transfer-chart");
    expect(figure.pathname).toBe("/api/v1/analysis/satellites/25544/transfer/figure");
    expect([...figure.searchParams.entries()]).toEqual([
      ["to", "48274"],
      ["depart", "2026-12-20T12:00:00.000Z"],
      ["tof_min_s", "1800"],
      ["tof_max_s", "9000"],
      ["format", "svg"],
    ]);
  });

  it("asks again when Compute is pressed again, leaving at that moment", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    try {
      vi.setSystemTime(new Date("2026-12-20T12:00:00Z"));
      renderView();
      const form = await screen.findByRole("form", { name: "Transfer" });
      fireEvent.change(within(form).getByLabelText("To NORAD"), { target: { value: "48274" } });
      fireEvent.click(within(form).getByRole("button", { name: "Compute" }));
      await screen.findByTestId("transfer-best");
      vi.setSystemTime(new Date("2026-12-20T12:20:00Z"));
      fireEvent.click(within(form).getByRole("button", { name: "Compute" }));
      await waitFor(() => expect(calls.filter((c) => c.path.endsWith("/transfer"))).toHaveLength(2));
      const departs = calls.filter((c) => c.path.endsWith("/transfer")).map((c) => c.params.get("depart"));
      expect(departs).toEqual(["2026-12-20T12:00:00.000Z", "2026-12-20T12:20:00.000Z"]);
    } finally {
      vi.useRealTimers();
    }
  });

  it("does not blame the atmosphere when no flight time has an arc", async () => {
    transferEmpty = true;
    renderView();
    const form = await screen.findByRole("form", { name: "Transfer" });
    fireEvent.change(within(form).getByLabelText("To NORAD"), { target: { value: "48274" } });
    fireEvent.click(within(form).getByRole("button", { name: "Compute" }));
    expect(await screen.findByTestId("transfer-best")).toHaveTextContent("no arc for any of the 96 flight times");
  });

  it("finds passes over a station and keeps the station in this browser", async () => {
    renderView();
    const form = await screen.findByRole("form", { name: "Ground station" });
    fireEvent.change(within(form).getByRole("textbox", { name: "Latitude °" }), { target: { value: "51.4779" } });
    fireEvent.change(within(form).getByRole("textbox", { name: "Longitude °" }), { target: { value: "-0.0015" } });
    fireEvent.click(within(form).getByRole("button", { name: "Find passes" }));
    const table = await screen.findByTestId("passes-table");
    expect(table).toHaveTextContent("192° SSW");
    expect(table).toHaveTextContent("19.6°");
    expect(table).toHaveTextContent("5 min 1 s");
    expect(within(table).getByText("4.2 days")).toHaveAttribute("data-stale");
    expect(JSON.parse(window.localStorage.getItem("orbital.groundStation")!)).toEqual({ lat: 51.4779, lon: -0.0015, heightM: 0 });
    await waitFor(() => expect(calls.some((c) => c.path.endsWith("/passes") && c.params.get("lat") === "51.4779")).toBe(true));
    // Each pass is a stem in the chart; its figure is drawn from the start the API reported.
    const chart = screen.getByTestId("passes-chart");
    expect(chart).toHaveTextContent("highest 20°");
    expect(chart).toHaveTextContent("threshold 10°");
    const figure = figureOf("passes-chart");
    expect(figure.pathname).toBe("/api/v1/analysis/satellites/25544/passes/figure");
    expect(figure.searchParams.get("start")).toBe("2026-12-20T12:00:00Z");
    expect(figure.searchParams.get("days")).toBe("2");
    expect(figure.searchParams.get("lat")).toBe("51.4779");
    // The station is on the map's figure too.
    expect(figureOf("ground-track-chart").searchParams.get("station_lat")).toBe("51.4779");
  });

  it("makes a report of what the page shows, and says when the API refuses", async () => {
    vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: vi.fn(() => "blob:x"), revokeObjectURL: vi.fn() }));
    window.localStorage.setItem("orbital.groundStation", JSON.stringify({ lat: 51.4779, lon: -0.0015, heightM: 46 }));
    renderView();
    const transfer = await screen.findByRole("form", { name: "Transfer" });
    fireEvent.change(within(transfer).getByLabelText("To NORAD"), { target: { value: "48274" } });
    fireEvent.change(within(transfer).getByLabelText("Leave (UTC)"), { target: { value: "2026-12-20T12:00" } });
    fireEvent.change(within(transfer).getByLabelText("to min"), { target: { value: "150" } });
    fireEvent.click(within(transfer).getByRole("button", { name: "Compute" }));
    fireEvent.change(screen.getByRole("textbox", { name: "Days" }), { target: { value: "3" } });
    await screen.findByTestId("transfer-best");
    const report = screen.getByTestId("report");
    expect(report).toHaveTextContent("your station (whose coordinates it will show), the transfer to NORAD 48274");
    fireEvent.click(within(report).getByRole("button", { name: "Create a report" }));
    fireEvent.change(within(report).getByRole("textbox", { name: "Title" }), { target: { value: " ISS study " } });
    fireEvent.click(await within(report).findByRole("checkbox", { name: "Report #3 · Vallado, D. et al. · 2006" }));
    fireEvent.click(within(report).getByRole("button", { name: "Download report" }));
    expect(await within(report).findByRole("status")).toHaveTextContent("Downloaded orbital-report-25544.zip.");
    expect(reported).toEqual({
      kind: "satellite",
      norad_id: 25544,
      title: "ISS study",
      notes: "",
      papers: [7],
      station: { lat_deg: 51.4779, lon_deg: -0.0015, height_m: 46, days: 3, min_elevation_deg: 10 },
      transfer: { to: 48274, depart: "2026-12-20T12:00:00.000Z", tof_max_s: 9000 },
    });
    reportRefused = true;
    fireEvent.click(within(report).getByRole("button", { name: "Download report" }));
    expect(await within(report).findByRole("alert")).toHaveTextContent("There is no paper 7 in the library.");
  });

  it("leaves a transfer that failed out of the report", async () => {
    transferRefused = true;
    vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: vi.fn(() => "blob:x"), revokeObjectURL: vi.fn() }));
    renderView();
    const form = await screen.findByRole("form", { name: "Transfer" });
    fireEvent.change(within(form).getByLabelText("To NORAD"), { target: { value: "99" } });
    fireEvent.click(within(form).getByRole("button", { name: "Compute" }));
    expect(await screen.findByText("There is no element set for 99.")).toBeInTheDocument();
    const report = screen.getByTestId("report");
    fireEvent.click(within(report).getByRole("button", { name: "Create a report" }));
    fireEvent.click(within(report).getByRole("button", { name: "Download report" }));
    await within(report).findByRole("status");
    expect(reported).toEqual({ kind: "satellite", norad_id: 25544, notes: "", papers: [] });
  });

  it("refuses an impossible station", async () => {
    renderView();
    const form = await screen.findByRole("form", { name: "Ground station" });
    fireEvent.change(within(form).getByRole("textbox", { name: "Latitude °" }), { target: { value: "95" } });
    fireEvent.change(within(form).getByRole("textbox", { name: "Longitude °" }), { target: { value: "0" } });
    fireEvent.click(within(form).getByRole("button", { name: "Find passes" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Latitude is −90 to 90");
    expect(calls.some((c) => c.path.endsWith("/passes"))).toBe(false);
  });

  it("explains a satellite that is not in the catalog", async () => {
    stateStatus = 404;
    renderView();
    expect(await screen.findByRole("alert")).toHaveTextContent("download a group holding it");
  });

  it("explains a number that is not a catalog number", () => {
    renderView(Number("abc"));
    expect(screen.getByRole("alert")).toHaveTextContent("is not a NORAD catalog number");
  });
});
