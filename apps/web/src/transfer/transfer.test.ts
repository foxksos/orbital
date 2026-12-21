import { describe, expect, it } from "vitest";
import { DEG, MU_EARTH_M3S2, R_EARTH_M } from "@/physics/constants";
import { meanAnomalyFromTrue, solveKepler } from "@/physics/kepler";
import {
  compareRequest,
  DEFAULT_SCENARIO,
  parseScenario,
  propellantRequest,
  radiusM,
  SCENARIO_PRESETS,
  scenarioToSearch,
  sweepRequest,
  withPreset,
} from "./scenario";
import {
  animationWindowS,
  burnGroups,
  deltaVSpentMs,
  spacecraftAt,
  type TransferResult,
  trajectoryView,
} from "./trajectory";

const R1 = R_EARTH_M + 300e3;
const R2 = 42_164e3;
const norm = (v: readonly number[]) => Math.hypot(...v);
const halfPeriod = (a: number) => Math.PI * Math.sqrt(a ** 3 / MU_EARTH_M3S2);

function burn(role: string, timeS: number, uDeg: number, dv: number, planeDeg = 0) {
  return {
    role: role as "departure",
    time_s: timeS,
    argument_of_latitude_deg: uDeg,
    radius_m: 0,
    delta_v_ms: dv,
    plane_change_deg: planeDeg,
    position_m: [uDeg === 0 ? 1 : -1, 0, 0] as [number, number, number],
    delta_v_vector_ms: [0, dv, 0] as [number, number, number],
  };
}

function coast(startS: number, a: number, e: number, argpDeg: number, inclinationDeg = 0) {
  return {
    start_time_s: startS,
    duration_s: halfPeriod(a),
    elements: {
      semi_major_axis_m: a,
      eccentricity: e,
      inclination_deg: inclinationDeg,
      raan_deg: 0,
      arg_periapsis_deg: argpDeg,
    },
  };
}

/** Hohmann 300 km -> GEO radius, built from the closed form (no API). */
function hohmannResult(): TransferResult {
  const a = (R1 + R2) / 2;
  const tof = halfPeriod(a);
  return {
    strategy: "hohmann",
    plane_change_strategy: null,
    intermediate_radius_m: null,
    delta_v_total_ms: 3892.554,
    time_of_flight_s: tof,
    burns: [burn("departure", 0, 0, 2425.73), burn("arrival", tof, 180, 1466.824)],
    coasts: [coast(0, a, (R2 - R1) / (R2 + R1), 0)],
  };
}

describe("scenario URL state", () => {
  it("defaults to the LEO 28.5° -> GEO comparison (GEO radius exactly 42,164 km)", () => {
    const scenario = parseScenario("");
    expect(scenario).toEqual(DEFAULT_SCENARIO);
    expect(radiusM(scenario.toAltitudeKm)).toBeCloseTo(42_164e3, 3);
  });

  it("round-trips through the query string and ignores malformed values", () => {
    const scenario = { ...DEFAULT_SCENARIO, fromAltitudeKm: 420.5, rbKm: 250_000, selected: "bi-elliptic" as const };
    expect(parseScenario(scenarioToSearch(scenario))).toEqual(scenario);
    expect(parseScenario("?from=abc&to=&sel=warp").fromAltitudeKm).toBe(DEFAULT_SCENARIO.fromAltitudeKm);
    expect(parseScenario("?sel=warp").selected).toBe(DEFAULT_SCENARIO.selected);
  });

  it("carries the spacecraft for the rocket equation, and asks for its propellant", () => {
    const scenario = { ...DEFAULT_SCENARIO, massKg: 2_500, massIs: "start" as const, ispS: 220 };
    expect(parseScenario(scenarioToSearch(scenario))).toEqual(scenario);
    expect(scenarioToSearch(scenario)).toContain("m=2500");
    expect(parseScenario("?mis=wet").massIs).toBe("final"); // the default: the mass delivered
    expect(propellantRequest(scenario, [2425.73, 1466.82])).toEqual({
      delta_vs_ms: [2425.73, 1466.82],
      mass_kg: 2_500,
      mass_is: "start",
      isp_s: 220,
    });
  });

  it("keeps the spacecraft when a scenario preset changes the orbits", () => {
    const mine = { ...DEFAULT_SCENARIO, massKg: 2_500, massIs: "start" as const, ispS: 220 };
    const lunar = SCENARIO_PRESETS[1]!.scenario;
    const next = withPreset(mine, lunar);
    expect(next.toAltitudeKm).toBe(lunar.toAltitudeKm);
    expect(next.selected).toBe("bi-elliptic");
    expect([next.massKg, next.massIs, next.ispS]).toEqual([2_500, "start", 220]);
  });

  it("asks the API for every strategy, in SI units", () => {
    const body = compareRequest(DEFAULT_SCENARIO);
    expect(body.initial).toEqual({ radius_m: R1, inclination_deg: 28.5 });
    expect(body.target.radius_m).toBeCloseTo(R2, 3);
    expect(body.strategies.map((s) => s.key)).toEqual([
      "hohmann",
      "plane-separate",
      "plane-combined",
      "bi-elliptic",
    ]);
    expect(body.strategies[3]).toMatchObject({ intermediate_radius_m: 100_000e3 });
    expect(sweepRequest(DEFAULT_SCENARIO).points).toBe(64);
  });
});

describe("spacecraft trajectory", () => {
  it("inverts Kepler's equation from the true anomaly", () => {
    for (const e of [0, 0.3, 0.73]) {
      for (const nu of [0, 1, Math.PI, 4, 7]) {
        const m = meanAnomalyFromTrue(nu, e);
        const eccentric = solveKepler(m, e);
        const back = 2 * Math.atan2(Math.sqrt(1 + e) * Math.sin(eccentric / 2), Math.sqrt(1 - e) * Math.cos(eccentric / 2));
        expect(Math.cos(back)).toBeCloseTo(Math.cos(nu), 12);
        expect(Math.sin(back)).toBeCloseTo(Math.sin(nu), 12);
      }
    }
  });

  it("rides the Hohmann ellipse from r1 to r2, then stays on the target circle", () => {
    const result = hohmannResult();
    const view = trajectoryView(result, { radius_m: R2, inclination_deg: 0 }, 0);
    const tof = result.time_of_flight_s;

    const start = spacecraftAt(view, 0);
    expect(start.phase).toEqual({ kind: "coast", index: 0, count: 1 });
    expect(start.state.position_m[0]).toBeCloseTo(R1, 3);

    const end = spacecraftAt(view, tof);
    expect(end.state.position_m[0]).toBeCloseTo(-R2, 2);
    expect(Math.abs(end.state.position_m[1])).toBeLessThan(1e-3);

    const after = spacecraftAt(view, tof + 1e-3);
    expect(after.phase).toEqual({ kind: "arrived" });
    expect(norm(after.state.position_m)).toBeCloseTo(R2, 2);
    expect(after.state.speed_ms).toBeCloseTo(Math.sqrt(MU_EARTH_M3S2 / R2), 6);
    expect(norm(after.state.position_m.map((v, k) => v - end.state.position_m[k]!))).toBeLessThan(10);
  });

  it("chains two coasts for a bi-elliptic transfer, continuous at r_b", () => {
    const rb = 100_000e3;
    const a1 = (R1 + rb) / 2;
    const a2 = (R2 + rb) / 2;
    const t1 = halfPeriod(a1);
    const t2 = halfPeriod(a2);
    const result: TransferResult = {
      ...hohmannResult(),
      strategy: "bi_elliptic",
      time_of_flight_s: t1 + t2,
      burns: [burn("departure", 0, 0, 1), burn("intermediate", t1, 180, 1), burn("arrival", t1 + t2, 0, 1)],
      coasts: [coast(0, a1, (rb - R1) / (rb + R1), 0), coast(t1, a2, (rb - R2) / (rb + R2), 0)],
    };
    const view = trajectoryView(result, { radius_m: R2, inclination_deg: 0 }, 0);

    const atRb = spacecraftAt(view, t1);
    expect(norm(atRb.state.position_m)).toBeCloseTo(rb, 0);
    const justAfter = spacecraftAt(view, t1 + 1e-3);
    expect(justAfter.phase).toEqual({ kind: "coast", index: 1, count: 2 });
    expect(norm(justAfter.state.position_m.map((v, k) => v - atRb.state.position_m[k]!))).toBeLessThan(10);
    expect(norm(spacecraftAt(view, t1 + t2).state.position_m)).toBeCloseTo(R2, 0);
  });

  it("places an inclined transfer in its plane", () => {
    const a = (R1 + R2) / 2;
    const e = (R2 - R1) / (R2 + R1);
    const result = { ...hohmannResult(), coasts: [coast(0, a, e, 0, 28.5)] };
    const view = trajectoryView(result, { radius_m: R2, inclination_deg: 0 }, 0);
    // At u = 90° (not half the flight time: the ellipse is fast near perigee) the
    // spacecraft is as far north as the orbit goes: latitude = inclination.
    const tAtNinety = meanAnomalyFromTrue(Math.PI / 2, e) / Math.sqrt(MU_EARTH_M3S2 / a ** 3);
    const { state } = spacecraftAt(view, tAtNinety);
    expect(Math.asin(state.position_m[2] / norm(state.position_m)) / DEG).toBeCloseTo(28.5, 9);
  });

  it("animates a little past arrival", () => {
    const view = trajectoryView(hohmannResult(), { radius_m: R2, inclination_deg: 0 }, 0);
    expect(animationWindowS(view)).toBeCloseTo(view.timeOfFlightS * 1.15, 6);
  });
});

describe("burn bookkeeping", () => {
  it("groups simultaneous burns and sums the Δv spent so far", () => {
    const result = hohmannResult();
    result.burns.push(burn("plane_change", result.time_of_flight_s, 180, 1513.678, 28.5));
    const groups = burnGroups(result);
    expect(groups.map((g) => g.burns.map((b) => b.number))).toEqual([[1], [2, 3]]);
    expect(deltaVSpentMs(result, 0)).toBeCloseTo(2425.73);
    expect(deltaVSpentMs(result, result.time_of_flight_s)).toBeCloseTo(2425.73 + 1466.824 + 1513.678);
  });
});
