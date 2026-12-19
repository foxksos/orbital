/** What the 3D view shows: active presets, the selected satellite, camera and overlays. */
import { create } from "zustand";
import { CUSTOM_PRESET_ID, type CustomOrbitDef, DEFAULT_ACTIVE } from "./presets";

/**
 * The assistant's orbit and the ISS preset share series color slot 1 (at most
 * three colored identities share the view), so they are never on together.
 */
const EXCLUSIVE: Record<string, string> = { [CUSTOM_PRESET_ID]: "iss", iss: CUSTOM_PRESET_ID };

export type CameraMode = "earth" | "geo" | "follow";

const GEO_CAMERA_ABOVE_KM = 10_000;

export interface ViewState {
  active: string[];
  selectedSatelliteId: string | null;
  cameraMode: CameraMode;
  showAxes: boolean;
  /** An orbit the assistant offered, shown as the "custom" preset. */
  customOrbit: CustomOrbitDef | null;
  togglePreset(presetId: string): void;
  /** Show an orbit from the assistant, on its own, with its satellite selected. */
  showCustomOrbit(orbit: CustomOrbitDef): void;
  select(satelliteId: string | null): void;
  setCameraMode(mode: CameraMode): void;
  setShowAxes(show: boolean): void;
}

export const useView = create<ViewState>()((set, get) => ({
  active: [...DEFAULT_ACTIVE],
  selectedSatelliteId: "iss-1",
  cameraMode: "earth",
  showAxes: true,
  customOrbit: null,
  togglePreset: (presetId) => {
    const { active, selectedSatelliteId, cameraMode } = get();
    const on = !active.includes(presetId);
    const partner = EXCLUSIVE[presetId];
    const next = on
      ? [...active.filter((id) => id !== partner), presetId]
      : active.filter((id) => id !== presetId);
    // Deselect a satellite whose preset is switched off.
    const off = on ? partner : presetId;
    const keepSelection = !off || !selectedSatelliteId?.startsWith(`${off}-`);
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
  showCustomOrbit: (customOrbit) =>
    set({
      customOrbit,
      active: [CUSTOM_PRESET_ID],
      selectedSatelliteId: `${CUSTOM_PRESET_ID}-1`,
      // The wide camera for orbits that reach far beyond low Earth orbit.
      cameraMode: customOrbit.apoapsis_altitude_km > GEO_CAMERA_ABOVE_KM ? "geo" : "earth",
    }),
  setCameraMode: (cameraMode) => set({ cameraMode }),
  setShowAxes: (showAxes) => set({ showAxes }),
}));
