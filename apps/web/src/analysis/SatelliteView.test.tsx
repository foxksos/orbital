import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { formatAzimuth, formatLatLon, formatSeconds, splitAtAntimeridian } from "./api";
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
let stateStatus = 200;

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

describe("SatelliteView", () => {
  it("shows where the satellite is, which element set says so, and its ground track", async () => {
    renderView();
    expect(await screen.findByRole("heading", { name: "ISS (ZARYA)" })).toBeInTheDocument();
    expect(screen.getByTestId("element-set")).toHaveTextContent("snapshot 1 of stations (download #4)");
    const position = screen.getByTestId("position");
    expect(position).toHaveTextContent("39.57° N");
    expect(position).toHaveTextContent("41.15° W");
    expect(position).toHaveTextContent("434.0 km");
    expect(await screen.findByTestId("ground-track")).toBeInTheDocument();
    const track = calls.find((c) => c.path.endsWith("/track"))!;
    expect(Number(track.params.get("minutes"))).toBeCloseTo(3 * 92.9, 5); // the last orbit and the next two
    expect(screen.getByTestId("model")).toHaveTextContent("astropy-iers-data");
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
