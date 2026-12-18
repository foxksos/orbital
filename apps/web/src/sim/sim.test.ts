import { describe, expect, it } from "vitest";
import { R_EARTH_M } from "@/physics/constants";
import { meanMotion, stateAtTime } from "@/physics/kepler";
import { gmstRad } from "@/physics/time";
import { createClock, initialEpochMs, MAX_FRAME_S, rateToPlay, WINDOW_S } from "./clock";
import { presetsAt } from "./presets";

const EPOCH = Date.UTC(2026, 11, 18, 0, 0, 0);

describe("simulation clock", () => {
  it("advances by real time × rate while playing", () => {
    const clock = createClock(EPOCH);
    clock.getState().setRate(60);
    clock.getState().advance(0.05);
    expect(clock.getState().elapsedS).toBeCloseTo(3);
    clock.getState().pause();
    clock.getState().advance(0.05);
    expect(clock.getState().elapsedS).toBeCloseTo(3);
  });

  it("caps a long frame so a background tab does not jump", () => {
    const clock = createClock(EPOCH);
    clock.getState().setRate(10);
    clock.getState().advance(30);
    expect(clock.getState().elapsedS).toBeCloseTo(MAX_FRAME_S * 10);
  });

  it("stops at the end of the window and will not play past it", () => {
    const clock = createClock(EPOCH);
    clock.getState().seek(WINDOW_S - 1);
    clock.getState().setRate(10_000);
    clock.getState().advance(0.1);
    expect(clock.getState()).toMatchObject({ elapsedS: WINDOW_S, playing: false });
    clock.getState().play();
    expect(clock.getState().playing).toBe(false);
  });

  it("clamps seeks to the window and resets to a new epoch", () => {
    const clock = createClock(EPOCH);
    clock.getState().seek(-5);
    expect(clock.getState().elapsedS).toBe(0);
    clock.getState().seek(1e9);
    expect(clock.getState().elapsedS).toBe(WINDOW_S);
    clock.getState().reset(EPOCH + 1000);
    expect(clock.getState()).toMatchObject({ epochMs: EPOCH + 1000, elapsedS: 0 });
  });

  it("takes a new window per scenario and picks a rate to play it", () => {
    const clock = createClock(EPOCH);
    clock.getState().seek(500);
    clock.getState().setWindow(20_000, 1_000 as never);
    expect(clock.getState()).toMatchObject({ windowS: 20_000, elapsedS: 0, playing: true });
    clock.getState().seek(1e9);
    expect(clock.getState().elapsedS).toBe(20_000);
    expect(rateToPlay(18_990, 40)).toBe(600); // a LEO -> GEO Hohmann in ~32 s
    expect(rateToPlay(3.4e6, 40)).toBe(100_000); // a 39-day bi-elliptic: as fast as offered
    expect(rateToPlay(30, 40)).toBe(1);
    expect(rateToPlay(30, 40, [60, 600])).toBe(60);
  });

  it("starts from ?epoch= when valid, else now rounded to the minute", () => {
    expect(initialEpochMs("?epoch=2026-12-18T00:00:00Z", 0)).toBe(EPOCH);
    expect(initialEpochMs("?epoch=garbage", EPOCH + 59_999)).toBe(EPOCH);
    expect(initialEpochMs("", EPOCH + 61_000)).toBe(EPOCH + 60_000);
  });
});

describe("presets", () => {
  const presets = presetsAt(EPOCH);

  it("have unique ids and satellites on their own orbits", () => {
    for (const ids of [
      presets.map((p) => p.id),
      presets.flatMap((p) => p.orbits.map((o) => o.id)),
      presets.flatMap((p) => p.satellites.map((s) => s.id)),
    ]) {
      expect(new Set(ids).size).toBe(ids.length);
    }
    for (const preset of presets) {
      const orbitIds = new Set(preset.orbits.map((o) => o.id));
      for (const sat of preset.satellites) expect(orbitIds.has(sat.orbitId)).toBe(true);
    }
  });

  it("stay inside the model's validity limits (100 km up to Earth's SOI)", () => {
    for (const orbit of presets.flatMap((p) => p.orbits)) {
      const { semi_major_axis_m: a, eccentricity: e } = orbit.elements;
      expect(a * (1 - e) - R_EARTH_M).toBeGreaterThan(100e3);
      expect(a * (1 + e)).toBeLessThan(924_500e3);
    }
  });

  it("put the GEO satellite over longitude 0° and keep it there", () => {
    const geo = presets.find((p) => p.id === "geo")!;
    const sat = geo.satellites[0]!;
    for (const t of [0, 3_600, 43_200]) {
      const { position_m } = stateAtTime(geo.orbits[0]!.elements, sat.meanAnomalyAtEpoch, t);
      const rightAscension = Math.atan2(position_m[1], position_m[0]);
      const longitude = rightAscension - gmstRad(EPOCH + t * 1000);
      const wrapped = Math.atan2(Math.sin(longitude), Math.cos(longitude));
      // 42,164 km gives a period 0.5 s short of a sidereal day, so the satellite drifts
      // east at (n − ω⊕), about 0.0022° a day: exactly that, and nothing else.
      const earthRate = (360.98564736629 * (Math.PI / 180)) / 86_400;
      const drift = (meanMotion(42_164e3) - earthRate) * t;
      expect(wrapped).toBeCloseTo(drift, 9);
    }
  });
});
