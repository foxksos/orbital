import { satelliteParity as parity } from "@orbital/golden";
import { describe, expect, it } from "vitest";
import {
  type Ephemeris,
  makeEphemeris,
  orbitArc,
  parseUtcMs,
  stateAt,
  stateAtSeconds,
  temeToGeodetic,
} from "./teme";

const eph = makeEphemeris({
  start: parity.start_utc,
  step_s: parity.step_s,
  t_s: parity.t_s,
  r_km: parity.r_km,
  v_km_s: parity.v_km_s,
});
const startMs = parseUtcMs(parity.start_utc);
const distance = (a: readonly number[], b: readonly number[]) =>
  Math.hypot(a[0]! - b[0]!, a[1]! - b[1]!, a[2]! - b[2]!);

describe("parseUtcMs", () => {
  it("keeps the microseconds Date.parse drops", () => {
    expect(parseUtcMs("2026-12-19T09:12:58.042368Z")).toBeCloseTo(Date.UTC(2026, 11, 19, 9, 12, 58) + 42.368, 6);
    expect(parseUtcMs("2026-12-19T09:12:58+00:00")).toBe(Date.UTC(2026, 11, 19, 9, 12, 58));
    expect(parseUtcMs("2026-12-19T10:12:58.5+01:00")).toBe(Date.UTC(2026, 11, 19, 9, 12, 58, 500));
    expect(() => parseUtcMs("yesterday")).toThrow(RangeError);
  });
});

describe("the ISS from the API's ephemeris (satellite_parity.json)", () => {
  it.each(parity.checks.map((c) => [c.t_s, c] as const))(
    "lands where SGP4 and Astropy put it, %f s in",
    (_t, check) => {
      const utcMs = startMs + check.t_s * 1_000;
      const state = stateAt(eph, utcMs);
      expect(state).not.toBeNull();
      // Interpolation: within metres of SGP4 itself.
      expect(distance(state!.r_km, check.r_teme_km)).toBeLessThanOrEqual(parity.tolerance.teme_km);
      // Earth orientation: GMST with UT1 = UTC against Astropy's full TEME -> ITRS -> WGS-84.
      const ground = temeToGeodetic(state!.r_km, utcMs);
      expect(Math.abs(ground.latDeg - check.lat_deg)).toBeLessThanOrEqual(parity.tolerance.lat_lon_deg);
      const dLon = ((ground.lonDeg - check.lon_deg + 540) % 360) - 180;
      expect(Math.abs(dLon)).toBeLessThanOrEqual(parity.tolerance.lat_lon_deg);
      expect(Math.abs(ground.heightKm - check.height_km)).toBeLessThanOrEqual(parity.tolerance.height_km);
    },
  );

  it("moves at the speed SGP4's positions imply", () => {
    const s = parity.checks[3]!.t_s;
    const state = stateAtSeconds(eph, s)!;
    const ahead = stateAtSeconds(eph, s + 0.5)!;
    const behind = stateAtSeconds(eph, s - 0.5)!;
    for (let k = 0; k < 3; k++) {
      expect(state.v_km_s[k]).toBeCloseTo(ahead.r_km[k]! - behind.r_km[k]!, 5);
    }
    expect(Math.hypot(...state.v_km_s)).toBeCloseTo(7.66, 1);
  });

  it("knows nothing outside its samples", () => {
    expect(stateAtSeconds(eph, -0.001)).toBeNull();
    expect(stateAtSeconds(eph, parity.t_s[parity.t_s.length - 1]! + 0.001)).toBeNull();
    expect(stateAtSeconds(eph, parity.t_s[parity.t_s.length - 1]!)).not.toBeNull();
    // At a sample, exactly the sample.
    expect(stateAtSeconds(eph, parity.t_s[5]!)!.r_km).toEqual(parity.r_km[5]);
  });
});

/** A synthetic ephemeris of a cubic polynomial, which Hermite reproduces exactly. */
function cubicEphemeris(times: number[]): Ephemeris {
  const p = (t: number) => [t ** 3 / 1e3, 2 * t ** 2 - t, 7 - t];
  const dp = (t: number) => [(3 * t ** 2) / 1e3, 4 * t - 1, -1];
  return makeEphemeris({
    start: "2026-12-21T00:00:00Z",
    step_s: 10,
    t_s: times,
    r_km: times.map(p),
    v_km_s: times.map(dp),
  });
}

describe("interpolation", () => {
  it("is exact for cubics, positions and rates", () => {
    const e = cubicEphemeris([0, 10, 20, 30]);
    const state = stateAtSeconds(e, 13.7)!;
    expect(state.r_km[0]).toBeCloseTo(13.7 ** 3 / 1e3, 10);
    expect(state.r_km[1]).toBeCloseTo(2 * 13.7 ** 2 - 13.7, 10);
    expect(state.v_km_s[1]).toBeCloseTo(4 * 13.7 - 1, 10);
  });

  it("does not bridge a gap where SGP4 failed", () => {
    const e = cubicEphemeris([0, 10, 20, 50, 60]);
    expect(stateAtSeconds(e, 15)).not.toBeNull();
    expect(stateAtSeconds(e, 35)).toBeNull();
    expect(stateAtSeconds(e, 55)).not.toBeNull();
  });

  it("rejects malformed arrays", () => {
    expect(() => makeEphemeris({ start: "2026-12-21T00:00:00Z", step_s: 1, t_s: [0, 1], r_km: [[0, 0, 0]], v_km_s: [] })).toThrow(
      RangeError,
    );
    expect(() =>
      makeEphemeris({ start: "2026-12-21T00:00:00Z", step_s: 1, t_s: [1, 0], r_km: [[0, 0, 0], [1, 1, 1]], v_km_s: [[0, 0, 0], [1, 1, 1]] }),
    ).toThrow(/increasing/);
  });
});

describe("orbitArc", () => {
  it("draws a whole revolution around now, in scene coordinates", () => {
    const out = new Float32Array(3 * 1_000);
    const period = (1440 / 15.49923112) * 60;
    const now = 3_000;
    const count = orbitArc(eph, now, period, 4, out);
    expect(count).toBeGreaterThan(150);
    // Scene: x = TEME x / 1000, y = TEME z / 1000, z = -TEME y / 1000.
    const first = stateAtSeconds(eph, now - period / 2)!.r_km;
    expect(out[0]).toBeCloseTo(first[0] / 1_000, 5);
    expect(out[1]).toBeCloseTo(first[2] / 1_000, 5);
    expect(out[2]).toBeCloseTo(-first[1] / 1_000, 5);
    // A revolution closes on itself (to J2's drift: a few km).
    const last = [out[3 * count - 3]!, out[3 * count - 2]!, out[3 * count - 1]!];
    expect(distance(last, [out[0]!, out[1]!, out[2]!]) * 1_000).toBeLessThan(60);
  });

  it("clips to the samples and fits a small buffer by spacing points out", () => {
    const small = new Float32Array(3 * 20);
    expect(orbitArc(eph, 0, 4_000, 4, small)).toBe(20);
    const e = cubicEphemeris([0, 10, 20, 50, 60]);
    const out = new Float32Array(300);
    // Around t = 55: the gap before it cuts the arc to [50, 60].
    expect(orbitArc(e, 55, 200, 1, out)).toBe(2);
    expect(orbitArc(e, 1_000, 200, 1, out)).toBe(0);
  });
});
