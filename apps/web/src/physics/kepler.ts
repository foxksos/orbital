/**
 * Two-body Kepler motion for animation: where a satellite is at time t.
 *
 * Numbers shown as results come from the backend; this module only moves
 * satellites along the orbits it draws. It is held to the same golden vectors
 * as the backend (packages/golden/propagation.json) to 1 mm over 10 orbits.
 */
import { MU_EARTH_M3S2, TWO_PI } from "./constants";

export type Vec3 = readonly [number, number, number];

/** Classical elements of a closed Earth orbit, angles in degrees. */
export interface OrbitElements {
  semi_major_axis_m: number;
  eccentricity: number;
  inclination_deg: number;
  raan_deg: number;
  arg_periapsis_deg: number;
}

export interface OrbitState {
  position_m: Vec3;
  velocity_ms: Vec3;
  /** True anomaly, radians in [0, 2π). */
  trueAnomaly: number;
  radius_m: number;
  speed_ms: number;
}

export function meanMotion(semiMajorAxisM: number): number {
  return Math.sqrt(MU_EARTH_M3S2 / semiMajorAxisM ** 3);
}

export function orbitalPeriod(semiMajorAxisM: number): number {
  return TWO_PI / meanMotion(semiMajorAxisM);
}

/** Remainder of x / 2π in [-π, π], like Python's math.remainder. */
function remainderTwoPi(x: number): number {
  return x - TWO_PI * Math.round(x / TWO_PI);
}

/**
 * Eccentric anomaly E from Kepler's equation M = E − e sin E, on the same
 * revolution as M (Newton's method from Danby's start M + 0.85 e sign(sin M)).
 */
export function solveKepler(meanAnomaly: number, e: number): number {
  if (!(e >= 0 && e < 1)) throw new RangeError(`eccentricity must be in [0, 1), got ${e}`);
  const m = remainderTwoPi(meanAnomaly);
  let eccentric = e > 0 ? m + 0.85 * e * Math.sign(Math.sin(m) || 1) : m;
  for (let k = 0; k < 50; k++) {
    const step = (eccentric - e * Math.sin(eccentric) - m) / (1 - e * Math.cos(eccentric));
    eccentric -= step;
    if (Math.abs(step) < 1e-15) break;
  }
  return eccentric + (meanAnomaly - m);
}

/** Mean anomaly M for true anomaly ν (radians), on the same revolution as ν. */
export function meanAnomalyFromTrue(trueAnomaly: number, e: number): number {
  const eccentric = 2 * Math.atan2(
    Math.sqrt(1 - e) * Math.sin(trueAnomaly / 2),
    Math.sqrt(1 + e) * Math.cos(trueAnomaly / 2),
  );
  const unwrapped = eccentric + TWO_PI * Math.round((trueAnomaly - eccentric) / TWO_PI);
  return unwrapped - e * Math.sin(unwrapped);
}

/** ECI state ``tS`` seconds after an epoch where the mean anomaly is M₀ (radians). */
export function stateAtTime(
  elements: OrbitElements,
  meanAnomalyAtEpoch: number,
  tS: number,
): OrbitState {
  const a = elements.semi_major_axis_m;
  const e = elements.eccentricity;
  const n = meanMotion(a);
  const eccentric = solveKepler(meanAnomalyAtEpoch + n * tS, e);
  const cosE = Math.cos(eccentric);
  const sinE = Math.sin(eccentric);
  const root = Math.sqrt(1 - e * e);
  // Perifocal position and velocity in eccentric anomaly.
  const x = a * (cosE - e);
  const y = a * root * sinE;
  const eDot = n / (1 - e * cosE);
  const vx = -a * sinE * eDot;
  const vy = a * root * cosE * eDot;

  const deg = Math.PI / 180;
  const co = Math.cos(elements.raan_deg * deg);
  const so = Math.sin(elements.raan_deg * deg);
  const cw = Math.cos(elements.arg_periapsis_deg * deg);
  const sw = Math.sin(elements.arg_periapsis_deg * deg);
  const ci = Math.cos(elements.inclination_deg * deg);
  const si = Math.sin(elements.inclination_deg * deg);
  const p: Vec3 = [co * cw - so * sw * ci, so * cw + co * sw * ci, sw * si];
  const q: Vec3 = [-co * sw - so * cw * ci, -so * sw + co * cw * ci, cw * si];

  const position: Vec3 = [x * p[0] + y * q[0], x * p[1] + y * q[1], x * p[2] + y * q[2]];
  const velocity: Vec3 = [vx * p[0] + vy * q[0], vx * p[1] + vy * q[1], vx * p[2] + vy * q[2]];
  const nu = Math.atan2(root * sinE, cosE - e);
  return {
    position_m: position,
    velocity_ms: velocity,
    trueAnomaly: nu < 0 ? nu + TWO_PI : nu,
    radius_m: a * (1 - e * cosE),
    speed_ms: Math.hypot(...velocity),
  };
}
