import { beforeEach, describe, expect, it } from "vitest";
import { R_EARTH_M } from "@/physics/constants";
import { customPreset } from "@/sim/presets";
import { useView } from "@/sim/view";
import { DEFAULT_SCENARIO } from "@/transfer/scenario";
import type { TransferDirective } from "./events";
import { argumentSummary, resultSummary } from "./summaries";
import { currentView, describeDirective, directiveScenario, useScene } from "./scene";

const R_KM = R_EARTH_M / 1_000;
const TRANSFER: TransferDirective = {
  kind: "transfer",
  initial_altitude_km: 300,
  initial_inclination_deg: 28.5,
  target_altitude_km: 35_786,
  target_inclination_deg: 0,
  strategy: "plane_change_combined",
  intermediate_apoapsis_altitude_km: null,
};

describe("transfer directives", () => {
  it("become a workbench scenario", () => {
    expect(directiveScenario(TRANSFER)).toEqual({
      fromAltitudeKm: 300,
      fromInclinationDeg: 28.5,
      toAltitudeKm: 35_786,
      toInclinationDeg: 0,
      raanDeg: 0,
      rbKm: DEFAULT_SCENARIO.rbKm,
      selected: "plane-combined",
    });
  });

  it("use the given r_b, or one beyond a far target", () => {
    const bi = directiveScenario({ ...TRANSFER, strategy: "bi_elliptic", intermediate_apoapsis_altitude_km: 500_000 });
    expect(bi.rbKm).toBeCloseTo(500_000 + R_KM, 6);
    expect(bi.selected).toBe("bi-elliptic");
    const far = directiveScenario({ ...TRANSFER, target_altitude_km: 384_400 - R_KM });
    expect(far.rbKm).toBeCloseTo(768_800, 6);
    const edge = directiveScenario({ ...TRANSFER, target_altitude_km: 800_000 });
    expect(edge.rbKm).toBe(924_500);
  });

  it("are described in one line", () => {
    expect(describeDirective(TRANSFER)).toBe("Transfer: 300 km, 28.5° → 35,786 km, 0° (combined plane change)");
  });
});

describe("orbit directives", () => {
  beforeEach(() => {
    useView.setState({ active: ["iss", "geo", "molniya"], selectedSatelliteId: "iss-1", customOrbit: null });
  });

  it("make a preset with the right shape", () => {
    const preset = customPreset({
      periapsis_altitude_km: 500,
      apoapsis_altitude_km: 39_000,
      inclination_deg: 63.4,
      raan_deg: 0,
      arg_periapsis_deg: 270,
    });
    const elements = preset.orbits[0]!.elements;
    const rp = R_EARTH_M + 500e3;
    const ra = R_EARTH_M + 39_000e3;
    expect(elements.semi_major_axis_m).toBeCloseTo((rp + ra) / 2, 6);
    expect(elements.semi_major_axis_m * (1 - elements.eccentricity)).toBeCloseTo(rp, 3);
    expect(preset.description).toBe("500 × 39,000 km, i = 63.4° (from the assistant)");
  });

  it("show the assistant's orbit alone, and keep it and the ISS apart", () => {
    const orbit = { periapsis_altitude_km: 400, apoapsis_altitude_km: 400, inclination_deg: 0, raan_deg: 0, arg_periapsis_deg: 0 };
    useView.getState().showCustomOrbit(orbit);
    expect(useView.getState()).toMatchObject({ active: ["custom"], selectedSatelliteId: "custom-1", customOrbit: orbit });
    useView.getState().togglePreset("iss");
    expect(useView.getState().active).toEqual(["iss"]);
    expect(useView.getState().selectedSatelliteId).toBeNull();
    useView.getState().togglePreset("custom");
    expect(useView.getState().active).toEqual(["custom"]);
  });
});

describe("current view", () => {
  it("describes the transfer on screen", () => {
    expect(currentView("/transfer", DEFAULT_SCENARIO, { active: [], custom: null })).toMatchObject({
      page: "transfer",
      initial_altitude_km: 300,
      selected: "plane-combined",
    });
  });

  it("lists visible orbits, with the assistant's orbit only when shown", () => {
    const custom = { periapsis_altitude_km: 1, apoapsis_altitude_km: 2, inclination_deg: 0, raan_deg: 0, arg_periapsis_deg: 0 };
    expect(currentView("/", null, { active: ["geo", "custom"], custom })).toEqual({
      page: "orbits",
      visible: ["geo"],
      custom,
    });
    expect(currentView("/", null, { active: ["geo"], custom })).toMatchObject({ custom: null });
  });

  it("names other pages", () => {
    expect(currentView("/model", null, { active: [], custom: null })).toEqual({ page: "model" });
    expect(currentView("/elsewhere", null, { active: [], custom: null })).toBeUndefined();
  });

  it("transfer requests carry a fresh nonce", () => {
    useScene.getState().requestTransfer(DEFAULT_SCENARIO);
    const first = useScene.getState().transferRequest?.nonce ?? 0;
    useScene.getState().requestTransfer(DEFAULT_SCENARIO);
    expect(useScene.getState().transferRequest?.nonce).toBe(first + 1);
  });
});

describe("trace summaries", () => {
  it("summarize arguments and results", () => {
    expect(argumentSummary("hohmann_transfer", { initial_altitude_km: 300, target_altitude_km: 35_786 })).toBe(
      "300 km → 35,786 km, i = 0°",
    );
    const ok = { id: "t", name: "hohmann_transfer", server: "orbital-mcp", ok: true, duration_ms: 1 };
    expect(
      resultSummary("hohmann_transfer", { ...ok, result: { delta_v_total_ms: 3892.6, time_of_flight: "5 h 16 min 30 s" } }),
    ).toBe("Δv 3,892.6 m/s · 5 h 16 min 30 s");
    expect(
      resultSummary("compare_transfers", {
        ...ok,
        result: {
          lowest_delta_v: "b",
          outcomes: [
            { key: "a", strategy: "A", delta_v_total_ms: 5 },
            { key: "b", strategy: "B", delta_v_total_ms: 4 },
          ],
        },
      }),
    ).toBe("2 strategies · lowest: B, Δv 4.0 m/s");
    expect(resultSummary("hohmann_transfer", { ...ok, ok: false, error: "below_minimum_altitude: too low\nmore" })).toBe(
      "below_minimum_altitude: too low",
    );
    expect(argumentSummary("unknown_tool", {})).toBe("");
  });
});
