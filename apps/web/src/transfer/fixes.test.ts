import { Vector3 } from "three";
import { describe, expect, it } from "vitest";
import { MU_EARTH_M3S2, R_EARTH_M } from "@/physics/constants";
import { fieldOf } from "./data";
import { spacecraftLive } from "./live";
import { placeSpacecraft, SPACECRAFT_ID } from "./placement";
import { trajectoryView, type TransferResult } from "./trajectory";

describe("fieldOf", () => {
  it("maps request errors to their inputs", () => {
    expect(fieldOf(["body", "initial", "radius_m"])).toBe("fromAltitudeKm");
    expect(fieldOf(["body", "target", "inclination_deg"])).toBe("toInclinationDeg");
    expect(fieldOf(["body", "raan_deg"])).toBe("raanDeg");
    expect(fieldOf(["body", "mass_kg"])).toBe("massKg");
    expect(fieldOf(["body", "isp_s"])).toBe("ispS");
  });

  it("maps a strategy's own error in a comparison to its input (the r_b field)", () => {
    expect(fieldOf(["strategies", 3, "intermediate_radius_m"])).toBe("rbKm");
    expect(fieldOf(["body", "strategies", 3, "intermediate_radius_m"])).toBe("rbKm");
    expect(fieldOf(["target", "inclination_deg"])).toBe("toInclinationDeg");
  });

  it("ignores locations that name no input", () => {
    expect(fieldOf(["body", "strategies"])).toBeNull();
    expect(fieldOf(["body", "strategies", 0, "kind"])).toBeNull();
    expect(fieldOf(["body", "initial", 2])).toBeNull();
  });
});

describe("placeSpacecraft", () => {
  const r1 = R_EARTH_M + 300e3;
  const r2 = 42_164e3;
  const a = (r1 + r2) / 2;
  const tof = Math.PI * Math.sqrt(a ** 3 / MU_EARTH_M3S2);
  const burn = (timeS: number, u: number) => ({
    role: "departure" as const,
    time_s: timeS,
    argument_of_latitude_deg: u,
    radius_m: 0,
    delta_v_ms: 1,
    plane_change_deg: 0,
    position_m: [0, 0, 0] as [number, number, number],
    delta_v_vector_ms: [0, 1, 0] as [number, number, number],
  });
  const result: TransferResult = {
    strategy: "hohmann",
    plane_change_strategy: null,
    intermediate_radius_m: null,
    delta_v_total_ms: 2,
    time_of_flight_s: tof,
    burns: [burn(0, 0), burn(tof, 180)],
    coasts: [
      {
        start_time_s: 0,
        duration_s: tof,
        elements: {
          semi_major_axis_m: a,
          eccentricity: (r2 - r1) / (r2 + r1),
          inclination_deg: 0,
          raan_deg: 0,
          arg_periapsis_deg: 0,
        },
      },
    ],
  };
  const view = trajectoryView(result, { radius_m: r2, inclination_deg: 0 }, 0);

  it("places the spacecraft on its trajectory", () => {
    const positions = new Map<string, Vector3>();
    const p = placeSpacecraft(positions, view, 0);
    expect(p?.x).toBeCloseTo(r1 / 1e6, 9);
    expect(positions.get(SPACECRAFT_ID)).toBe(p);
    expect(spacecraftLive.phase).toEqual({ kind: "coast", index: 0, count: 1 });
  });

  it("removes it, and its telemetry, while there is no trajectory", () => {
    const positions = new Map<string, Vector3>();
    placeSpacecraft(positions, view, 100);
    expect(placeSpacecraft(positions, null, 100)).toBeNull();
    expect(positions.has(SPACECRAFT_ID)).toBe(false);
    expect(spacecraftLive).toEqual({ state: null, phase: null });
  });
});
