import { describe, expect, it } from "vitest";
import { formatBytes, formatDuration, formatWhen } from "./format";

describe("data formatting", () => {
  it("formats durations the way the rules are written", () => {
    expect(formatDuration(3)).toBe("3 s");
    expect(formatDuration(900)).toBe("15 min");
    expect(formatDuration(7_200)).toBe("2 h");
    expect(formatDuration(5_400)).toBe("1.5 h");
    expect(formatDuration(86_400)).toBe("1 day");
    expect(formatDuration(172_800)).toBe("2 days");
  });

  it("formats times in UTC", () => {
    expect(formatWhen("2027-01-15T08:00:00Z")).toBe("2027-01-15 08:00:00 UTC");
    expect(formatWhen("not a time")).toBe("not a time");
  });

  it("formats sizes in decimal units", () => {
    expect(formatBytes(512)).toBe("512 B");
    expect(formatBytes(48_210)).toBe("48.2 kB");
    expect(formatBytes(3_100_000)).toBe("3.1 MB");
  });
});
