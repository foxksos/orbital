/**
 * Earth orientation for the 3D view: Greenwich mean sidereal time.
 *
 * IAU-1982 GMST (Vallado eq. 3-47) with UT1 taken as UTC (|UT1 − UTC| < 0.9 s,
 * under 0.004°). Precession, nutation and polar motion are not modeled.
 */
import { TWO_PI } from "./constants";

/** 2000-01-01T12:00:00Z, the J2000.0 epoch, in Unix milliseconds. */
export const J2000_MS = Date.UTC(2000, 0, 1, 12, 0, 0);

/** Julian centuries since J2000.0 for a UTC instant (Unix ms). */
export function centuriesSinceJ2000(utcMs: number): number {
  return (utcMs - J2000_MS) / 86_400_000 / 36_525;
}

/** GMST in radians, in [0, 2π). */
export function gmstRad(utcMs: number): number {
  const t = centuriesSinceJ2000(utcMs);
  const seconds =
    67_310.54841 + (876_600 * 3_600 + 8_640_184.812866) * t + 0.093104 * t * t - 6.2e-6 * t ** 3;
  const radians = ((((seconds / 240) % 360) + 360) % 360) * (Math.PI / 180);
  return radians >= TWO_PI ? 0 : radians;
}
