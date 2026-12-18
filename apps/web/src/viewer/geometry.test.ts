import { describe, expect, it } from "vitest";
import { seededRandom, segmentHitsSphere } from "./geometry";

const o = { x: 0, y: 0, z: 0 };

describe("segmentHitsSphere", () => {
  it("detects a point hidden behind the sphere", () => {
    expect(segmentHitsSphere({ x: -10, y: 0, z: 0 }, { x: 10, y: 0, z: 0 }, o, 1)).toBe(true);
  });

  it("ignores points in front of or beside the sphere", () => {
    expect(segmentHitsSphere({ x: -10, y: 0, z: 0 }, { x: -2, y: 0, z: 0 }, o, 1)).toBe(false);
    expect(segmentHitsSphere({ x: -10, y: 2, z: 0 }, { x: 10, y: 2, z: 0 }, o, 1)).toBe(false);
  });

  it("treats a degenerate segment as unoccluded", () => {
    expect(segmentHitsSphere({ x: 5, y: 0, z: 0 }, { x: 5, y: 0, z: 0 }, o, 1)).toBe(false);
  });
});

describe("seededRandom", () => {
  it("is deterministic and in [0, 1)", () => {
    const a = seededRandom(42);
    const b = seededRandom(42);
    const values = Array.from({ length: 1000 }, () => a());
    expect(values).toEqual(Array.from({ length: 1000 }, () => b()));
    expect(Math.min(...values)).toBeGreaterThanOrEqual(0);
    expect(Math.max(...values)).toBeLessThan(1);
  });
});
