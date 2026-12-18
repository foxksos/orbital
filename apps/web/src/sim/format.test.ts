import { describe, expect, it } from "vitest";
import { formatElapsed, formatKm, formatPeriod, formatRate, formatSpeed, formatUtc } from "./format";

describe("formatting", () => {
  it("formats UTC instants and elapsed time", () => {
    expect(formatUtc(Date.UTC(2026, 11, 18, 4, 5, 6, 400))).toBe("2026-12-18 04:05:06 UTC");
    expect(formatElapsed(0)).toBe("T+ 00:00:00");
    expect(formatElapsed(3_723.9)).toBe("T+ 01:02:03");
    expect(formatElapsed(93_784)).toBe("T+ 1 d 02:03:04");
  });

  it("formats physical readouts with units", () => {
    expect(formatPeriod(5_578.2)).toBe("92.97 min");
    expect(formatPeriod(43_175.1)).toBe("11.99 h");
    expect(formatKm(35_786_000)).toBe("35,786 km");
    expect(formatSpeed(7_660.4)).toBe("7.660 km/s");
    expect(formatRate(10_000)).toBe("×10,000");
  });
});
