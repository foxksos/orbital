import { beforeEach, describe, expect, it } from "vitest";
import {
  elementAgeText,
  followSatsInUrl,
  MAX_REAL_SATELLITES,
  noradOf,
  parseSats,
  realId,
  simTimeMs,
  useRealSatellites,
  withSats,
} from "./real";
import { useView } from "./view";

describe("real satellites in the URL", () => {
  it("reads ?sats= leniently: valid, distinct, at most twelve", () => {
    expect(parseSats("?sats=25544,48274")).toEqual([25544, 48274]);
    expect(parseSats("?epoch=2026-12-19T00:00:00Z&sats=25544,%2025544,x,-3,0,1.5,20580")).toEqual([25544, 20580]);
    expect(parseSats("?sats=")).toEqual([]);
    expect(parseSats("")).toEqual([]);
    const many = Array.from({ length: 20 }, (_, k) => k + 1).join(",");
    expect(parseSats(`?sats=${many}`)).toHaveLength(MAX_REAL_SATELLITES);
  });

  it("writes ?sats= and keeps the other parameters", () => {
    expect(withSats("?epoch=2026-12-19T00:00:00Z", [25544, 48274])).toBe("?epoch=2026-12-19T00%3A00%3A00Z&sats=25544,48274");
    expect(withSats("?sats=1&epoch=x", [])).toBe("?epoch=x");
    expect(withSats("", [])).toBe("");
    expect(parseSats(withSats("?epoch=x", [7, 8]))).toEqual([7, 8]);
  });

  it("names real satellites apart from the presets", () => {
    expect(realId(25544)).toBe("sat-25544");
    expect(noradOf("sat-25544")).toBe(25544);
    expect(noradOf("iss-1")).toBeNull();
    expect(noradOf(null)).toBeNull();
  });

  it("reads the clock's instant", () => {
    expect(simTimeMs({ epochMs: 1_000, elapsedS: 2.5 })).toBe(3_500);
  });

  it("says how old an element set is, a few milliseconds early counting as none", () => {
    expect(elementAgeText(1.2)).toBe("1.2 days old");
    expect(elementAgeText(-4e-9)).toBe("0.0 h old"); // the clock 0.4 ms before the epoch
    expect(elementAgeText(-0.1)).toBe("epoch in 2.4 h"); // published ahead of its epoch
  });
});

describe("the set of shown satellites", () => {
  beforeEach(() => {
    useRealSatellites.setState({ norads: [] });
    useView.setState({ selectedSatelliteId: null });
  });

  it("follows ?sats= after a navigation that keeps the workbench mounted", () => {
    useRealSatellites.getState().replace([25544, 20580]);
    useView.setState({ selectedSatelliteId: "sat-20580" });
    followSatsInUrl("?sats=25544");
    expect(useRealSatellites.getState().norads).toEqual([25544]);
    expect(useView.getState().selectedSatelliteId).toBeNull(); // HST is no longer shown
    useView.setState({ selectedSatelliteId: "sat-25544" });
    followSatsInUrl(""); // the header's link to "/"
    expect(useRealSatellites.getState().norads).toEqual([]);
    expect(useView.getState().selectedSatelliteId).toBeNull();
    // A URL that already matches changes nothing (the store writes ?sats= itself).
    useRealSatellites.getState().replace([7]);
    const before = useRealSatellites.getState().norads;
    followSatsInUrl("?sats=7");
    expect(useRealSatellites.getState().norads).toBe(before);
  });

  it("adds once, up to the limit, and removes", () => {
    const { add, remove } = useRealSatellites.getState();
    expect(add(25544)).toBe(true);
    expect(add(25544)).toBe(false);
    expect(add(0)).toBe(false);
    for (let n = 1; n < MAX_REAL_SATELLITES; n++) add(n);
    expect(useRealSatellites.getState().norads).toHaveLength(MAX_REAL_SATELLITES);
    expect(add(99_999)).toBe(false);
    remove(25544);
    expect(useRealSatellites.getState().norads).not.toContain(25544);
  });

  it("replaces the whole set, cleaned", () => {
    useRealSatellites.getState().replace([5, 5, -1, 6]);
    expect(useRealSatellites.getState().norads).toEqual([5, 6]);
  });
});
