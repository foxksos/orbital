/**
 * From ECI (meters, Z toward the north pole) to three.js scene coordinates.
 *
 * Scene axes: x = ECI x (vernal equinox), y = ECI z (north, three.js "up"),
 * z = −ECI y. That is a proper rotation (−90° about x), so handedness is
 * preserved. One scene unit is 1,000 km, which keeps coordinates in a
 * comfortable range for the camera (docs/ARCHITECTURE.md §3.1).
 */
import type { Vec3 } from "./kepler";

export const SCENE_UNIT_M = 1_000_000;
export const SCENE_UNIT_KM = SCENE_UNIT_M / 1_000;

export function eciToScene(position: Vec3): Vec3 {
  return [position[0] / SCENE_UNIT_M, position[2] / SCENE_UNIT_M, -position[1] / SCENE_UNIT_M];
}

/** A TEME position in km (SGP4's frame and unit) in scene coordinates; see teme.ts. */
export function temeKmToScene(rKm: Vec3): Vec3 {
  return [rKm[0] / SCENE_UNIT_KM, rKm[2] / SCENE_UNIT_KM, -rKm[1] / SCENE_UNIT_KM];
}

/** Flat [x, y, z, x, y, z, …] scene coordinates for a list of ECI points. */
export function eciPathToScene(points: readonly (readonly number[])[]): Float32Array {
  const out = new Float32Array(points.length * 3);
  points.forEach((p, k) => {
    if (p.length !== 3) throw new RangeError(`point ${k} has ${p.length} coordinates`);
    out[3 * k] = p[0]! / SCENE_UNIT_M;
    out[3 * k + 1] = p[2]! / SCENE_UNIT_M;
    out[3 * k + 2] = -p[1]! / SCENE_UNIT_M;
  });
  return out;
}

/**
 * Rotation of the Earth mesh about the scene's +y axis.
 *
 * The equirectangular texture on a three.js sphere puts Greenwich (texture
 * center) on the mesh's local +x and 90° E on local −z. Rotating by +GMST
 * about +y turns local +x toward −z, i.e. toward ECI +y: the Greenwich
 * meridian then sits GMST east of the vernal equinox, as it should.
 */
export function earthRotationY(gmst: number): number {
  return gmst;
}
