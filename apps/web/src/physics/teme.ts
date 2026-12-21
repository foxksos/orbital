/**
 * Real satellites in the 3D view: SGP4 ephemerides from the API, interpolated.
 *
 * The API samples SGP4 on a regular grid (TEME, km) with the time derivative
 * of the positions; cubic Hermite interpolation between samples stays within
 * metres of SGP4 itself (each ephemeris reports how close). The browser runs
 * no SGP4 of its own.
 *
 * TEME is the frame the 3D view already draws in: its Earth turns by GMST
 * (IAU 1982) about the TEME z axis, which is exactly how TEME relates to the
 * Earth, so positions go into the scene without further rotation. The view
 * takes UT1 = UTC and leaves out polar motion: tens of metres on the ground
 * (checked against Astropy in teme.test.ts).
 */
import { SCENE_UNIT_KM } from "./frames";
import type { Vec3 } from "./kepler";
import { gmstRad } from "./time";

/** WGS-84 ellipsoid, km. */
const WGS84_A_KM = 6378.137;
const WGS84_F = 1 / 298.257223563;
const WGS84_E2 = WGS84_F * (2 - WGS84_F);

export interface Ephemeris {
  /** The instant of t = 0, Unix milliseconds (fractional: the API gives microseconds). */
  startMs: number;
  stepS: number;
  /** Seconds from startMs, increasing; a gap is where SGP4 failed. */
  t: Float64Array;
  /** Positions (km) and their rates (km/s), flat [x, y, z, x, y, z, …]. */
  r: Float64Array;
  v: Float64Array;
}

export interface EphemerisState {
  r_km: [number, number, number];
  v_km_s: [number, number, number];
}

/**
 * Unix milliseconds of an ISO-8601 UTC time, keeping digits past the
 * millisecond (Date.parse drops them, and 0.4 ms is 3 m for a low orbit).
 */
export function parseUtcMs(iso: string): number {
  const match = /^(.*T\d\d:\d\d:\d\d)(\.\d+)?(Z|[+-]\d\d:\d\d)$/.exec(iso);
  if (!match) {
    const ms = Date.parse(iso);
    if (!Number.isFinite(ms)) throw new RangeError(`not a time: ${iso}`);
    return ms;
  }
  const whole = Date.parse(`${match[1]}${match[3]}`);
  if (!Number.isFinite(whole)) throw new RangeError(`not a time: ${iso}`);
  return whole + (match[2] ? Number(match[2]) * 1_000 : 0);
}

/** An ephemeris from the API's arrays (validated: a malformed one fails loudly, not as NaN). */
export function makeEphemeris(source: {
  start: string;
  step_s: number;
  t_s: readonly number[];
  r_km: readonly (readonly number[])[];
  v_km_s: readonly (readonly number[])[];
}): Ephemeris {
  const n = source.t_s.length;
  if (source.r_km.length !== n || source.v_km_s.length !== n) {
    throw new RangeError("t_s, r_km and v_km_s differ in length");
  }
  const t = Float64Array.from(source.t_s);
  const r = new Float64Array(3 * n);
  const v = new Float64Array(3 * n);
  for (let i = 0; i < n; i++) {
    const p = source.r_km[i]!;
    const q = source.v_km_s[i]!;
    if (p.length !== 3 || q.length !== 3) throw new RangeError(`state ${i} is not three-dimensional`);
    if (i > 0 && !(t[i]! > t[i - 1]!)) throw new RangeError(`times not increasing at ${i}`);
    r.set(p, 3 * i);
    v.set(q, 3 * i);
  }
  return { startMs: parseUtcMs(source.start), stepS: source.step_s, t, r, v };
}

/** Seconds from the ephemeris start to a UTC instant (Unix ms). */
export function secondsInto(eph: Ephemeris, utcMs: number): number {
  return (utcMs - eph.startMs) / 1_000;
}

/** Index i with t[i] <= s < t[i + 1], or -1 (outside, or s at or past the last sample). */
function interval(eph: Ephemeris, s: number): number {
  const { t, stepS } = eph;
  const n = t.length;
  if (n < 2 || !(s >= t[0]!) || s > t[n - 1]!) return -1;
  if (s === t[n - 1]) return n - 2;
  // A regular grid: guess, then fall back to bisection around gaps.
  let i = Math.min(n - 2, Math.floor((s - t[0]!) / stepS));
  if (!(t[i]! <= s && s < t[i + 1]!)) {
    let lo = 0;
    let hi = n - 1;
    while (hi - lo > 1) {
      const mid = (lo + hi) >> 1;
      if (t[mid]! <= s) lo = mid;
      else hi = mid;
    }
    i = lo;
  }
  return i;
}

/** The cubic Hermite position at s in interval i, into r[at..at+2]; its rate into v if given. */
function writeHermite(eph: Ephemeris, i: number, s: number, r: number[], at: number, v?: number[]) {
  const { t } = eph;
  const h = t[i + 1]! - t[i]!;
  const u = (s - t[i]!) / h;
  const u2 = u * u;
  const u3 = u2 * u;
  const h00 = 2 * u3 - 3 * u2 + 1;
  const h10 = u3 - 2 * u2 + u;
  const h01 = -2 * u3 + 3 * u2;
  const h11 = u3 - u2;
  for (let k = 0; k < 3; k++) {
    const p0 = eph.r[3 * i + k]!;
    const p1 = eph.r[3 * i + 3 + k]!;
    const m0 = eph.v[3 * i + k]! * h;
    const m1 = eph.v[3 * i + 3 + k]! * h;
    r[at + k] = h00 * p0 + h10 * m0 + h01 * p1 + h11 * m1;
    if (v) {
      // The derivative of the same polynomial, so speed matches the motion.
      v[k] = ((6 * u2 - 6 * u) * p0 + (3 * u2 - 4 * u + 1) * m0 + (6 * u - 6 * u2) * p1 + (3 * u2 - 2 * u) * m1) / h;
    }
  }
}

/** The interval to interpolate in at s, or -1: outside the samples or across a gap. */
function usableInterval(eph: Ephemeris, s: number): number {
  const i = interval(eph, s);
  if (i < 0 || eph.t[i + 1]! - eph.t[i]! > eph.stepS * 1.5) return -1;
  return i;
}

/**
 * Position and velocity at ``s`` seconds into the ephemeris, by cubic Hermite
 * interpolation; null outside the samples or across a gap (SGP4 failed there).
 */
export function stateAtSeconds(eph: Ephemeris, s: number): EphemerisState | null {
  const i = usableInterval(eph, s);
  if (i < 0) return null;
  const out: EphemerisState = { r_km: [0, 0, 0], v_km_s: [0, 0, 0] };
  writeHermite(eph, i, s, out.r_km, 0, out.v_km_s);
  return out;
}

/** The state at a UTC instant (Unix ms). */
export function stateAt(eph: Ephemeris, utcMs: number): EphemerisState | null {
  return stateAtSeconds(eph, secondsInto(eph, utcMs));
}

export interface Geodetic {
  latDeg: number;
  /** East, in (-180, 180]. */
  lonDeg: number;
  heightKm: number;
}

/** WGS-84 latitude, longitude and height of a TEME position (km) at a UTC instant. */
export function temeToGeodetic(rKm: Vec3, utcMs: number): Geodetic {
  // TEME to the Earth-fixed frame: a rotation by GMST about z (UT1 = UTC, no polar motion).
  const theta = gmstRad(utcMs);
  const c = Math.cos(theta);
  const s = Math.sin(theta);
  const x = c * rKm[0] + s * rKm[1];
  const y = -s * rKm[0] + c * rKm[1];
  const z = rKm[2];
  const p = Math.hypot(x, y);
  let lat = Math.atan2(z, p * (1 - WGS84_E2));
  for (let k = 0; k < 8; k++) {
    const sin = Math.sin(lat);
    const n = WGS84_A_KM / Math.sqrt(1 - WGS84_E2 * sin * sin);
    lat = Math.atan2(z + WGS84_E2 * n * sin, p);
  }
  const sin = Math.sin(lat);
  const n = WGS84_A_KM / Math.sqrt(1 - WGS84_E2 * sin * sin);
  // Stable at every latitude (no division by cos φ).
  const heightKm = p * Math.cos(lat) + z * sin - (WGS84_A_KM * WGS84_A_KM) / n;
  return { latDeg: (lat * 180) / Math.PI, lonDeg: (Math.atan2(y, x) * 180) / Math.PI, heightKm };
}

/**
 * Points along the orbit from ``s - span / 2`` to ``s + span / 2`` (seconds
 * into the ephemeris), about ``perStep`` per sample interval (fewer if
 * ``out`` cannot hold them), clipped to the samples and cut at gaps so the
 * arc through ``s`` remains. Written into ``out`` as flat scene coordinates
 * (temeKmToScene in frames.ts); returns how many points.
 */
export function orbitArc(eph: Ephemeris, s: number, span: number, perStep: number, out: Float32Array): number {
  const { t } = eph;
  const n = t.length;
  if (n < 2) return 0;
  const from = Math.max(t[0]!, s - span / 2);
  const to = Math.min(t[n - 1]!, s + span / 2);
  if (!(to > from)) return 0;
  const capacity = Math.floor(out.length / 3);
  if (capacity < 2) return 0;
  const step = Math.max(eph.stepS / perStep, (to - from) / (capacity - 1));
  const count = Math.min(capacity, Math.ceil((to - from) / step - 1e-9) + 1);
  const scratch = [0, 0, 0];
  let w = 0;
  for (let k = 0; k < count; k++) {
    const time = Math.min(to, from + k * step);
    const i = usableInterval(eph, time);
    if (i < 0) {
      if (time > s) break; // a gap after s: the arc ends there
      w = 0; // a gap before s: start again after it
      continue;
    }
    writeHermite(eph, i, time, scratch, 0);
    out[3 * w] = scratch[0]! / SCENE_UNIT_KM;
    out[3 * w + 1] = scratch[2]! / SCENE_UNIT_KM;
    out[3 * w + 2] = -scratch[1]! / SCENE_UNIT_KM;
    w++;
  }
  return w;
}
