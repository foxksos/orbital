import { golden, propagation } from "@orbital/golden";
import { describe, expect, it } from "vitest";
import { DEG, MU_EARTH_M3S2, R_EARTH_M, TWO_PI } from "./constants";
import { earthRotationY, eciPathToScene, eciToScene, SCENE_UNIT_M } from "./frames";
import { orbitalPeriod, solveKepler, stateAtTime } from "./kepler";
import { gmstRad, J2000_MS } from "./time";

describe("constants", () => {
  it("equal the backend's (via the golden files)", () => {
    expect(MU_EARTH_M3S2).toBe(golden.constants.mu_earth_m3s2);
    expect(MU_EARTH_M3S2).toBe(propagation.constants.mu_earth_m3s2);
    expect(R_EARTH_M).toBe(golden.constants.r_earth_m);
  });
});

describe("Kepler animator", () => {
  it.each(propagation.kepler.map((c) => [c.id, c] as const))(
    "matches the golden %s orbit over ten revolutions",
    (_id, c) => {
      const m0 = c.elements.mean_anomaly_at_epoch_deg * DEG;
      expect(orbitalPeriod(c.elements.semi_major_axis_m)).toBeCloseTo(c.period_s, 6);
      for (const sample of c.samples) {
        const state = stateAtTime(c.elements, m0, sample.t_s);
        for (let k = 0; k < 3; k++) {
          expect(Math.abs(state.position_m[k]! - sample.position_m[k]!)).toBeLessThanOrEqual(
            c.tolerance.position_m,
          );
          expect(Math.abs(state.velocity_ms[k]! - sample.velocity_ms[k]!)).toBeLessThanOrEqual(
            c.tolerance.velocity_ms,
          );
        }
        expect(state.radius_m).toBeCloseTo(Math.hypot(...state.position_m), 3);
      }
    },
  );

  it.each([0, 0.0005, 0.3, 0.74, 0.95, 0.99])("solves Kepler's equation for e = %s", (e) => {
    for (const m of [-7, -0.1, 0, 1e-9, 1, Math.PI, 4, 25]) {
      const eccentric = solveKepler(m, e);
      expect(eccentric - e * Math.sin(eccentric)).toBeCloseTo(m, 12);
    }
  });

  it("rejects open orbits", () => {
    expect(() => solveKepler(1, 1)).toThrow(RangeError);
  });

  it("reports the true anomaly in [0, 2π)", () => {
    const molniya = propagation.kepler.find((c) => c.id === "molniya")!;
    for (const t of [0, 1000, 20_000, 40_000]) {
      const { trueAnomaly } = stateAtTime(molniya.elements, 0, t);
      expect(trueAnomaly).toBeGreaterThanOrEqual(0);
      expect(trueAnomaly).toBeLessThan(TWO_PI);
    }
  });
});

describe("sidereal time", () => {
  it.each(propagation.gmst.map((g) => [g.id, g] as const))("matches the golden %s value", (_id, g) => {
    const actual = gmstRad(Date.parse(g.utc)) / DEG;
    const difference = ((actual - g.gmst_deg + 540) % 360) - 180;
    expect(Math.abs(difference)).toBeLessThan(1e-7);
  });

  it("advances 360.9856° per day", () => {
    const day = gmstRad(J2000_MS + 86_400_000) - gmstRad(J2000_MS);
    expect((((day / DEG) % 360) + 360) % 360).toBeCloseTo(0.98564736629, 6);
  });
});

describe("scene frame", () => {
  it("maps ECI axes to the scene: x stays, north is up, +y goes to −z", () => {
    expect(eciToScene([SCENE_UNIT_M, 0, 0])).toEqual([1, 0, -0]);
    expect(eciToScene([0, 0, SCENE_UNIT_M])).toEqual([0, 1, -0]);
    expect(eciToScene([0, SCENE_UNIT_M, 0])).toEqual([0, 0, -1]);
  });

  it("is a proper rotation (keeps handedness): x × y = z in both frames", () => {
    const u = SCENE_UNIT_M;
    const [x, y, z] = [eciToScene([u, 0, 0]), eciToScene([0, u, 0]), eciToScene([0, 0, u])];
    const cross = [
      x[1] * y[2] - x[2] * y[1],
      x[2] * y[0] - x[0] * y[2],
      x[0] * y[1] - x[1] * y[0],
    ];
    cross.forEach((c, k) => expect(c).toBeCloseTo(z[k]!, 15));
  });

  it("flattens paths in the same frame", () => {
    expect(Array.from(eciPathToScene([[1e6, 2e6, 3e6]]))).toEqual([1, 3, -2]);
    expect(() => eciPathToScene([[1, 2]])).toThrow(RangeError);
  });

  it("rotates Greenwich GMST east of the vernal equinox", () => {
    // A mesh rotated by θ about +y moves local +x (Greenwich) to (cos θ, 0, −sin θ),
    // which in ECI is (cos θ, sin θ, 0): longitude 0 at right ascension θ.
    const theta = earthRotationY(1.1);
    const greenwichScene: [number, number, number] = [Math.cos(theta), 0, -Math.sin(theta)];
    const greenwichEci = [greenwichScene[0], -greenwichScene[2], greenwichScene[1]];
    expect(Math.atan2(greenwichEci[1]!, greenwichEci[0]!)).toBeCloseTo(1.1, 12);
  });
});
