/**
 * Scene directives from the assistant's show_* tools, and what the app shows
 * for them. The 3D views own their state; this module only translates a
 * directive into a transfer scenario or a custom orbit and hands it over.
 */
import { create } from "zustand";
import { R_EARTH_M } from "@/physics/constants";
import { DEFAULT_SCENARIO, type Scenario, type StrategyKey } from "@/transfer/scenario";
import type { OrbitDirective, SceneDirective, TransferDirective, TransferStrategy, ViewContext } from "./events";

const R_EARTH_KM = R_EARTH_M / 1_000;
/** Earth's sphere of influence, km from the center (the API's limit for r_b). */
const SOI_KM = 924_500;

const STRATEGY_KEYS: Record<TransferStrategy, StrategyKey> = {
  hohmann: "hohmann",
  plane_change_separate: "plane-separate",
  plane_change_combined: "plane-combined",
  bi_elliptic: "bi-elliptic",
};

export const STRATEGY_FROM_KEY: Record<StrategyKey, TransferStrategy> = {
  hohmann: "hohmann",
  "plane-separate": "plane_change_separate",
  "plane-combined": "plane_change_combined",
  "bi-elliptic": "bi_elliptic",
};

/** The transfer workbench scenario for a directive. */
export function directiveScenario(d: TransferDirective): Scenario {
  const largerKm = R_EARTH_KM + Math.max(d.initial_altitude_km, d.target_altitude_km);
  const rbKm =
    d.intermediate_apoapsis_altitude_km !== null
      ? R_EARTH_KM + d.intermediate_apoapsis_altitude_km
      : // No r_b given: the workbench default, or twice the larger orbit if that is beyond it.
        Math.min(Math.max(DEFAULT_SCENARIO.rbKm, 2 * largerKm), SOI_KM);
  return {
    fromAltitudeKm: d.initial_altitude_km,
    fromInclinationDeg: d.initial_inclination_deg,
    toAltitudeKm: d.target_altitude_km,
    toInclinationDeg: d.target_inclination_deg,
    raanDeg: 0,
    rbKm,
    selected: STRATEGY_KEYS[d.strategy],
  };
}

export type CustomOrbit = Omit<OrbitDirective, "kind">;

export function directiveOrbit(d: OrbitDirective): CustomOrbit {
  return {
    periapsis_altitude_km: d.periapsis_altitude_km,
    apoapsis_altitude_km: d.apoapsis_altitude_km,
    inclination_deg: d.inclination_deg,
    raan_deg: d.raan_deg,
    arg_periapsis_deg: d.arg_periapsis_deg,
  };
}

/** One line describing a directive, for its card in the chat. */
export function describeDirective(d: SceneDirective): string {
  const n = (v: number) => v.toLocaleString("en-US", { maximumFractionDigits: 3 });
  if (d.kind === "orbit") {
    const shape =
      d.periapsis_altitude_km === d.apoapsis_altitude_km
        ? `${n(d.periapsis_altitude_km)} km circular`
        : `${n(d.periapsis_altitude_km)} × ${n(d.apoapsis_altitude_km)} km`;
    return `Orbit: ${shape}, i = ${n(d.inclination_deg)}°`;
  }
  const labels: Record<TransferStrategy, string> = {
    hohmann: "Hohmann",
    plane_change_separate: "separate plane change",
    plane_change_combined: "combined plane change",
    bi_elliptic: "bi-elliptic",
  };
  return (
    `Transfer: ${n(d.initial_altitude_km)} km, ${n(d.initial_inclination_deg)}° → ` +
    `${n(d.target_altitude_km)} km, ${n(d.target_inclination_deg)}° (${labels[d.strategy]})`
  );
}

/**
 * Hand-over between the chat and the 3D views. A view reads its request when it
 * mounts and whenever `nonce` changes; the transfer workbench also publishes
 * the scenario on screen, which the assistant sends as context.
 */
interface SceneState {
  transferRequest: { scenario: Scenario; nonce: number } | null;
  /** The scenario the transfer workbench shows, while it is mounted. */
  transferOnScreen: Scenario | null;
  requestTransfer(scenario: Scenario): void;
  publishTransfer(scenario: Scenario | null): void;
}

export const useScene = create<SceneState>()((set, get) => ({
  transferRequest: null,
  transferOnScreen: null,
  requestTransfer: (scenario) =>
    set({ transferRequest: { scenario, nonce: (get().transferRequest?.nonce ?? 0) + 1 } }),
  publishTransfer: (transferOnScreen) => set({ transferOnScreen }),
}));

/** The view description sent with a message: what is on screen, numbers only. */
export function currentView(
  pathname: string,
  transfer: Scenario | null,
  orbits: { active: string[]; custom: CustomOrbit | null },
): ViewContext | undefined {
  if (pathname.startsWith("/transfer") && transfer) {
    return {
      page: "transfer",
      initial_altitude_km: transfer.fromAltitudeKm,
      initial_inclination_deg: transfer.fromInclinationDeg,
      target_altitude_km: transfer.toAltitudeKm,
      target_inclination_deg: transfer.toInclinationDeg,
      raan_deg: transfer.raanDeg,
      intermediate_radius_km: transfer.rbKm,
      selected: transfer.selected,
    };
  }
  if (pathname === "/") {
    const presets = ["iss", "geo", "molniya", "gps"] as const;
    return {
      page: "orbits",
      visible: presets.filter((id) => orbits.active.includes(id)),
      custom: orbits.active.includes("custom") ? orbits.custom : null,
    };
  }
  if (pathname.startsWith("/model")) return { page: "model" };
  if (pathname.startsWith("/status")) return { page: "status" };
  return undefined;
}
