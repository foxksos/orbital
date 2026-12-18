/** What the 3D view shows: active presets, the selected satellite, camera and overlays. */
import { create } from "zustand";
import { DEFAULT_ACTIVE } from "./presets";

export type CameraMode = "earth" | "geo" | "follow";

export interface ViewState {
  active: string[];
  selectedSatelliteId: string | null;
  cameraMode: CameraMode;
  showAxes: boolean;
  togglePreset(presetId: string): void;
  select(satelliteId: string | null): void;
  setCameraMode(mode: CameraMode): void;
  setShowAxes(show: boolean): void;
}

export const useView = create<ViewState>()((set, get) => ({
  active: [...DEFAULT_ACTIVE],
  selectedSatelliteId: "iss-1",
  cameraMode: "earth",
  showAxes: true,
  togglePreset: (presetId) => {
    const { active, selectedSatelliteId, cameraMode } = get();
    const on = !active.includes(presetId);
    const next = on ? [...active, presetId] : active.filter((id) => id !== presetId);
    // Deselect a satellite whose preset is switched off.
    const keepSelection = on || !selectedSatelliteId?.startsWith(presetId);
    set({
      active: next,
      selectedSatelliteId: keepSelection ? selectedSatelliteId : null,
      cameraMode: !keepSelection && cameraMode === "follow" ? "earth" : cameraMode,
    });
  },
  select: (satelliteId) =>
    set((s) => ({
      selectedSatelliteId: satelliteId,
      cameraMode: satelliteId === null && s.cameraMode === "follow" ? "earth" : s.cameraMode,
    })),
  setCameraMode: (cameraMode) => set({ cameraMode }),
  setShowAxes: (showAxes) => set({ showAxes }),
}));
