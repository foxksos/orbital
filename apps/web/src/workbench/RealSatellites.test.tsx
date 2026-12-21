import { satelliteParity as parity } from "@orbital/golden";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { formatLatLon } from "@/analysis/api";
import { makeEphemeris, parseUtcMs, stateAt, temeToGeodetic } from "@/physics/teme";
import { createClock } from "@/sim/clock";
import { SimulationProvider } from "@/sim/context";
import { liveReal } from "@/sim/live";
import { useRealSatellites } from "@/sim/real";
import { useView } from "@/sim/view";
import { ScenarioPanel } from "./ScenarioPanel";

const SNAPSHOT = {
  id: 3,
  group: "stations",
  downloaded_at: "2026-12-20T10:00:00Z",
  objects: 17,
  epoch_min: null,
  epoch_max: null,
  fetch_id: 4,
  sha256: "ab".repeat(32),
  url: "https://celestrak.org/NORAD/elements/gp.php?GROUP=stations&FORMAT=csv",
};

const EPHEMERIS = {
  element_set: {
    norad_id: 25544,
    object_name: "ISS (ZARYA)",
    object_id: "1998-067A",
    regime: "LEO",
    epoch: parity.epoch,
    perigee_km: 412.8,
    apogee_km: 422.2,
    inclination_deg: 51.63,
    period_min: 92.9,
    snapshot: SNAPSHOT,
  },
  frame: "TEME",
  start: parity.start_utc,
  step_s: parity.step_s,
  t_s: parity.t_s,
  r_km: parity.r_km,
  v_km_s: parity.v_km_s,
  interpolation_error_m: parity.interpolation_error_m,
  model: {
    propagator: "SGP4 (sgp4 2.27, Vallado's implementation), WGS-72, TEME",
    frames: "TEME → ITRS by GMST (IAU 1982) and polar motion",
    earth_orientation: "IERS finals2000A from astropy-iers-data 0.2026.12.14",
    accuracy: "SGP4 is accurate to about 1 km at the element set's epoch.",
  },
};

const GROUPS = {
  groups: [
    { name: "stations", title: "Space stations", section: "Special interest", tracked: false, snapshot: SNAPSHOT },
    {
      name: "active",
      title: "Active satellites",
      section: "Special interest",
      tracked: false,
      snapshot: { ...SNAPSHOT, id: 1, group: "active", objects: 16_954 },
    },
    { name: "gps-ops", title: "GPS operational", section: "Navigation", tracked: false, snapshot: null },
  ],
  auto_refresh: false,
  check_every_s: 600,
};

/** Ten minutes into the fixture's ephemeris. */
const EPOCH_MS = parseUtcMs(parity.start_utc) + 600_000;
let calls: URL[] = [];

beforeEach(() => {
  calls = [];
  liveReal.clear();
  useRealSatellites.setState({ norads: [] });
  useView.setState({ active: [], selectedSatelliteId: null, cameraMode: "earth" });
  vi.stubGlobal(
    "fetch",
    vi.fn(async (request: Request) => {
      const url = new URL(request.url);
      calls.push(url);
      if (url.pathname.endsWith("/25544/ephemeris")) return Response.json(EPHEMERIS);
      if (url.pathname.endsWith("/20580/ephemeris")) {
        return Response.json({ ...EPHEMERIS, element_set: { ...EPHEMERIS.element_set, norad_id: 20580, object_name: "HST" } });
      }
      if (url.pathname.endsWith("/ephemeris")) {
        return Response.json(
          { detail: [{ type: "no_element_set", loc: [], msg: "There is no element set for 99 in the catalog: download a group holding it." }] },
          { status: 404 },
        );
      }
      if (url.pathname.endsWith("/v1/data/groups")) return Response.json(GROUPS);
      if (url.pathname.endsWith("/v1/data/satellites")) {
        const hit = { norad_id: 20580, object_name: "HST", regime: "LEO" };
        return Response.json({ satellites: url.searchParams.get("q") === "HST" ? [hit] : [], total: 1 });
      }
      return Response.json({}, { status: 404 });
    }),
  );
});

afterEach(() => vi.unstubAllGlobals());

function renderPanel() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <SimulationProvider clock={createClock(EPOCH_MS)}>
        <ScenarioPanel />
      </SimulationProvider>
    </QueryClientProvider>,
  );
}

describe("real satellites in the scenario panel", () => {
  it("asks the API for the clock's window and lists the satellite with its data age", async () => {
    useRealSatellites.setState({ norads: [25544] });
    renderPanel();
    const list = screen.getByRole("list", { name: "Real satellites" });
    await waitFor(() => expect(within(list).getByRole("button", { name: /^ISS \(ZARYA\)/ })).toBeInTheDocument());
    expect(list).toHaveTextContent(/25544 · elements \d+(\.\d)? h old/);

    const request = calls.find((u) => u.pathname.endsWith("/ephemeris"))!;
    expect(request.searchParams.get("start")).toBe(new Date(EPOCH_MS).toISOString());
    expect(request.searchParams.get("hours")).toBe("72");
    expect(request.searchParams.get("pad")).toBe("true");
  });

  it("shows where the selected satellite is, as the satellite pages would", async () => {
    useRealSatellites.setState({ norads: [25544] });
    useView.setState({ selectedSatelliteId: "sat-25544" });
    // The frame loop's latest state (no WebGL here).
    const eph = makeEphemeris(EPHEMERIS);
    const state = stateAt(eph, EPOCH_MS)!;
    liveReal.set(25544, { utcMs: EPOCH_MS, ...state });
    const ground = temeToGeodetic(state.r_km, EPOCH_MS);

    renderPanel();
    expect(screen.getByLabelText("Selected satellite")).toHaveValue("sat-25544");
    await waitFor(() => expect(screen.getByTestId("real-latitude")).toHaveTextContent(formatLatLon(ground.latDeg, "lat")));
    expect(screen.getByTestId("real-longitude")).toHaveTextContent(formatLatLon(ground.lonDeg, "lon"));
    expect(screen.getByTestId("real-height")).toHaveTextContent(`${ground.heightKm.toFixed(1)} km`);
    expect(screen.getByTestId("real-source")).toHaveTextContent("snapshot 3 of stations (download #4)");
    expect(screen.getByTestId("real-source")).toHaveTextContent(`within ${parity.interpolation_error_m.toFixed(1)} m of SGP4`);
    expect(screen.getByRole("link", { name: /Satellite page/ })).toHaveAttribute("href", "/satellites/25544");
  });

  it("shows a newly selected satellite's own position at once, never the previous one's", async () => {
    useRealSatellites.setState({ norads: [25544, 20580] });
    useView.setState({ selectedSatelliteId: "sat-25544" });
    const eph = makeEphemeris(EPHEMERIS);
    const iss = stateAt(eph, EPOCH_MS)!;
    const hst = stateAt(eph, EPOCH_MS + 1_200_000)!; // somewhere else on the orbit
    liveReal.set(25544, { utcMs: EPOCH_MS, ...iss });
    liveReal.set(20580, { utcMs: EPOCH_MS + 1_200_000, ...hst });
    const issLat = formatLatLon(temeToGeodetic(iss.r_km, EPOCH_MS).latDeg, "lat");
    const hstLat = formatLatLon(temeToGeodetic(hst.r_km, EPOCH_MS + 1_200_000).latDeg, "lat");
    expect(hstLat).not.toBe(issLat);

    renderPanel();
    const list = screen.getByRole("list", { name: "Real satellites" });
    await waitFor(() => expect(within(list).getByRole("button", { name: /^HST/ })).toBeInTheDocument());
    expect(screen.getByTestId("real-latitude")).toHaveTextContent(issLat);
    act(() => useView.setState({ selectedSatelliteId: "sat-20580" }));
    // No wait for the 200 ms refresh: the readouts start from HST's own state.
    expect(screen.getByTestId("real-source")).toHaveTextContent("NORAD 20580");
    expect(screen.getByTestId("real-latitude")).toHaveTextContent(hstLat);
  });

  it("finds catalog satellites by name in the largest downloaded group, and adds them", async () => {
    renderPanel();
    fireEvent.change(screen.getByLabelText("Find a catalog satellite"), { target: { value: "HST" } });
    const matches = await screen.findByRole("list", { name: "Matches" });
    fireEvent.click(await within(matches).findByRole("button", { name: /HST/ }));
    expect(useRealSatellites.getState().norads).toEqual([20580]);
    expect(useView.getState().selectedSatelliteId).toBe("sat-20580");
    const search = calls.find((u) => u.pathname.endsWith("/v1/data/satellites"))!;
    expect(search.searchParams.get("group")).toBe("active");
  });

  it("adds by NORAD number, explains a satellite the catalog lacks, and removes it", async () => {
    renderPanel();
    fireEvent.change(screen.getByLabelText("Find a catalog satellite"), { target: { value: "99" } });
    fireEvent.click(screen.getByRole("button", { name: "Show NORAD 99" }));
    expect(await screen.findByText(/There is no element set for 99/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Remove NORAD 99" }));
    expect(useRealSatellites.getState().norads).toEqual([]);
    expect(useView.getState().selectedSatelliteId).toBeNull();
  });
});
