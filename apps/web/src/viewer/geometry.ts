/** Small geometry helpers for the 3D view (scene units). */

type Point = { x: number; y: number; z: number };

/**
 * Whether the segment from ``a`` to ``b`` passes through the sphere (center
 * ``c``, radius ``r``): used to hide labels of satellites behind the Earth.
 */
export function segmentHitsSphere(a: Point, b: Point, c: Point, r: number): boolean {
  const dx = b.x - a.x;
  const dy = b.y - a.y;
  const dz = b.z - a.z;
  const fx = a.x - c.x;
  const fy = a.y - c.y;
  const fz = a.z - c.z;
  const qa = dx * dx + dy * dy + dz * dz;
  const qb = 2 * (fx * dx + fy * dy + fz * dz);
  const qc = fx * fx + fy * fy + fz * fz - r * r;
  const discriminant = qb * qb - 4 * qa * qc;
  if (qa === 0 || discriminant < 0) return false;
  const root = Math.sqrt(discriminant);
  const t1 = (-qb - root) / (2 * qa);
  const t2 = (-qb + root) / (2 * qa);
  return (t1 > 0 && t1 < 1) || (t2 > 0 && t2 < 1);
}

/** Deterministic pseudo-random numbers in [0, 1) (mulberry32). */
export function seededRandom(seed: number): () => number {
  let state = seed >>> 0;
  return () => {
    state = (state + 0x6d2b79f5) >>> 0;
    let t = state;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4_294_967_296;
  };
}

/** A label's rectangle on screen, CSS pixels. */
export interface Box {
  x: number;
  y: number;
  w: number;
  h: number;
}

export function boxesOverlap(a: Box, b: Box, gap = 2): boolean {
  return a.x < b.x + b.w + gap && b.x < a.x + a.w + gap && a.y < b.y + b.h + gap && b.y < a.y + a.h + gap;
}

/**
 * Which labels to show, given in priority order: each one unless it would
 * overlap one shown before it (null: not on screen at all).
 */
export function declutter(boxes: readonly (Box | null)[]): boolean[] {
  const shown: Box[] = [];
  return boxes.map((box) => {
    if (!box || shown.some((other) => boxesOverlap(other, box))) return false;
    shown.push(box);
    return true;
  });
}
