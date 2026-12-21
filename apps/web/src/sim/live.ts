/**
 * Latest animated state of each satellite, written by the frame loop and read
 * by text readouts a few times a second (no React state per frame).
 */
import type { OrbitState, Vec3 } from "@/physics/kepler";

export const liveStates = new Map<string, OrbitState>();

export interface RealLiveState {
  /** The instant of the state (Unix ms, UTC). */
  utcMs: number;
  r_km: Vec3;
  v_km_s: Vec3;
}

/** Real satellites by NORAD number; null: the clock is outside the satellite's ephemeris. */
export const liveReal = new Map<number, RealLiveState | null>();
