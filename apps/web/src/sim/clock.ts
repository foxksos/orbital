/**
 * The simulation clock: an epoch (UTC) plus elapsed simulated seconds.
 *
 * The 3D view advances it once per animation frame; controls read and set
 * it. A vanilla zustand store, so the frame loop can read it without React
 * re-rendering.
 */
import { createStore } from "zustand/vanilla";

/** Rates offered in the UI: simulated seconds per real second. */
export const RATES = [1, 10, 60, 600, 3_600, 10_000, 100_000] as const;
export type Rate = (typeof RATES)[number];

/** Default timeline length (72 h: six Molniya or three GEO revolutions). */
export const WINDOW_S = 72 * 3_600;

/** The slowest of ``rates`` that plays ``windowS`` in at most ``seconds`` of real time. */
export function rateToPlay(windowS: number, seconds: number, rates: readonly Rate[] = RATES): Rate {
  return rates.find((rate) => windowS / rate <= seconds) ?? rates[rates.length - 1]!;
}

/** Largest real-time step taken in one frame, so a backgrounded tab does not jump. */
export const MAX_FRAME_S = 0.1;

export interface ClockState {
  epochMs: number;
  elapsedS: number;
  /** Length of the scrubbable timeline, seconds. */
  windowS: number;
  rate: Rate;
  playing: boolean;
  play(): void;
  pause(): void;
  toggle(): void;
  setRate(rate: Rate): void;
  seek(elapsedS: number): void;
  /** Advance by a real-time step (seconds); stops at the end of the window. */
  advance(realDtS: number): void;
  /** Start over at a new epoch. */
  reset(epochMs: number): void;
  /** A new timeline length; restarts at 0 and plays at ``rate``. */
  setWindow(windowS: number, rate: Rate): void;
}

const clamp = (value: number, low: number, high: number) => Math.min(high, Math.max(low, value));

export function createClock(epochMs: number, windowS: number = WINDOW_S) {
  return createStore<ClockState>()((set, get) => ({
    epochMs,
    elapsedS: 0,
    windowS,
    rate: 600,
    playing: true,
    play: () => set({ playing: get().elapsedS < get().windowS }),
    pause: () => set({ playing: false }),
    toggle: () => (get().playing ? get().pause() : get().play()),
    setRate: (rate) => set({ rate }),
    seek: (elapsedS) => set({ elapsedS: clamp(elapsedS, 0, get().windowS) }),
    advance: (realDtS) => {
      const { playing, rate, elapsedS, windowS: end } = get();
      if (!playing) return;
      const next = elapsedS + clamp(realDtS, 0, MAX_FRAME_S) * rate;
      set(next >= end ? { elapsedS: end, playing: false } : { elapsedS: next });
    },
    reset: (newEpochMs) => set({ epochMs: newEpochMs, elapsedS: 0 }),
    setWindow: (newWindowS, rate) =>
      set({ windowS: Math.max(1, newWindowS), elapsedS: 0, rate, playing: true }),
  }));
}

export type ClockStore = ReturnType<typeof createClock>;

/** The epoch to start from: ``?epoch=<ISO UTC>`` if given, else now (to the minute). */
export function initialEpochMs(search: string, nowMs: number): number {
  const requested = new URLSearchParams(search).get("epoch");
  if (requested) {
    const parsed = Date.parse(requested);
    if (Number.isFinite(parsed)) return parsed;
  }
  return Math.floor(nowMs / 60_000) * 60_000;
}
