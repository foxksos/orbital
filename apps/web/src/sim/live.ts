/**
 * Latest animated state of each satellite, written by the frame loop and read
 * by text readouts a few times a second (no React state per frame).
 */
import type { OrbitState } from "@/physics/kepler";

export const liveStates = new Map<string, OrbitState>();
