import { describe, expect, it } from "vitest";
import {
  enclosingTicks,
  timeTicks,
  axisFormatter,
  formatDuration,
  linearScale,
  logScale,
  logTicks,
  nearestIndex,
  niceLinearTicks,
  padded,
} from "./scales";

describe("scales", () => {
  it("map domains to ranges, linearly and logarithmically", () => {
    expect(linearScale([0, 10], [0, 100])(2.5)).toBe(25);
    expect(linearScale([0, 10], [100, 0])(10)).toBe(0);
    const log = logScale([10, 1000], [0, 200]);
    expect(log(10)).toBe(0);
    expect(log(100)).toBeCloseTo(100);
    expect(() => logScale([0, 10], [0, 1])).toThrow(RangeError);
  });

  it("make round ticks", () => {
    expect(niceLinearTicks(3_700, 5_500, 4)).toEqual([4_000, 4_500, 5_000, 5_500]);
    expect(niceLinearTicks(0, 1, 5)).toEqual([0, 0.2, 0.4, 0.6, 0.8, 1]);
    expect(logTicks(40_000, 900_000)).toEqual([50_000, 100_000, 200_000, 500_000]);
    expect(logTicks(384_400, 924_500)).toEqual([400_000, 600_000, 800_000]);
  });

  it("pad domains and format axes", () => {
    expect(padded([0, 100], 0.1)).toEqual([-10, 110]);
    expect(axisFormatter([1_000, 2_000])(1_500)).toBe("1,500");
    expect(axisFormatter([50_000, 500_000])(200_000)).toBe("200K");
    expect(axisFormatter([1e5, 1e6])(1e6)).toBe("1M");
    expect(formatDuration(1_800)).toBe("30 min");
    expect(formatDuration(5.3 * 3_600)).toBe("5.3 h");
    expect(formatDuration(39.1 * 86_400)).toBe("39 d");
    expect(nearestIndex([1, 5, 9], 6.9)).toBe(1);
    expect(formatDuration(86_400)).toBe("1 d");
  });

  it("put time ticks on human values", () => {
    expect(timeTicks(3 * 3_600, 3 * 86_400).map(formatDuration)).toEqual(["6 h", "12 h", "1 d", "2 d"]);
    expect(timeTicks(600, 500 * 86_400).length).toBeLessThanOrEqual(6);
  });

  it("enclose a range in round ticks", () => {
    expect(enclosingTicks(-9.9, 17.9, 5)).toEqual([-10, 0, 10, 20]);
    expect(enclosingTicks(410, 440, 4)).toEqual([410, 420, 430, 440]);
  });
});
