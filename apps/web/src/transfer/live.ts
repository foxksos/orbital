/** Latest spacecraft state, written by the frame loop and read by telemetry. */
import type { OrbitState } from "@/physics/kepler";
import type { Phase } from "./trajectory";

export const spacecraftLive: { state: OrbitState | null; phase: Phase | null } = {
  state: null,
  phase: null,
};
