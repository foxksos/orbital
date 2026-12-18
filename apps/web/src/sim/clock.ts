/**
 * The simulation clock: an epoch (UTC) plus elapsed simulated seconds.
 *
 * The 3D view advances it once per animation frame; controls read and set
 * it. A vanilla zustand store, so the frame loop can read it without React
 * re-rendering.
 */
import { createStore } from "zustand/vanilla";

/** Rates offered in the UI: simulated seconds per real second. */
export const RATES = [1, 10, 60, 600, 3_600, 10_000] as const;
export type Rate = (typeof RATES)[number];

/** Length of the scrubbable timeline (72 h: six Molniya or three GEO revolutions). */
export const WINDOW_S = 72 * 3_600;

/** Largest real-time step taken in one frame, so a backgrounded tab does not jump. */
export const MAX_FRAME_S = 0.1;

export interface ClockState {
  epochMs: number;
  elapsedS: number;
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
}

const clamp = (value: number, low: number, high: number) => Math.min(high, Math.max(low, value));

export function createClock(epochMs: number) {
  return createStore<ClockState>()((set, get) => ({
    epochMs,
    elapsedS: 0,
    rate: 600,
    playing: true,
    play: () => set({ playing: get().elapsedS < WINDOW_S }),
    pause: () => set({ playing: false }),
    toggle: () => (get().playing ? get().pause() : get().play()),
    setRate: (rate) => set({ rate }),
    seek: (elapsedS) => set({ elapsedS: clamp(elapsedS, 0, WINDOW_S) }),
    advance: (realDtS) => {
      const { playing, rate, elapsedS } = get();
      if (!playing) return;
      const next = elapsedS + clamp(realDtS, 0, MAX_FRAME_S) * rate;
      set(next >= WINDOW_S ? { elapsedS: WINDOW_S, playing: false } : { elapsedS: next });
    },
    reset: (newEpochMs) => set({ epochMs: newEpochMs, elapsedS: 0 }),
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
