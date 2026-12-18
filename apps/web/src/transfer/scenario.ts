/**
 * A transfer scenario: two circular orbits and the strategies to compare.
 * It lives in the URL, so a scenario can be shared as a link.
 */
import type { components } from "@/lib/api/schema";
import { R_EARTH_M } from "@/physics/constants";

export type CompareRequest = components["schemas"]["CompareRequest"];
export type SweepRequest = components["schemas"]["BiEllipticSweepRequest"];

export type StrategyKey = "hohmann" | "plane-separate" | "plane-combined" | "bi-elliptic";

export interface Scenario {
  /** Altitudes above Earth's equatorial radius, km. */
  fromAltitudeKm: number;
  fromInclinationDeg: number;
  toAltitudeKm: number;
  toInclinationDeg: number;
  raanDeg: number;
  /** Bi-elliptic intermediate apoapsis, km from Earth's center (a radius). */
  rbKm: number;
  selected: StrategyKey;
}

export const STRATEGIES: { key: StrategyKey; label: string; short: string }[] = [
  { key: "hohmann", label: "Hohmann", short: "Hohmann" },
  { key: "plane-separate", label: "Hohmann + separate plane change", short: "Separate plane change" },
  { key: "plane-combined", label: "Hohmann, plane change combined at apoapsis", short: "Combined plane change" },
  { key: "bi-elliptic", label: "Bi-elliptic", short: "Bi-elliptic" },
];

const GEO_ALTITUDE_KM = 42_164 - R_EARTH_M / 1_000; // r = 42,164 km exactly

export const ORBIT_PRESETS: { label: string; altitudeKm: number }[] = [
  { label: "LEO 300 km", altitudeKm: 300 },
  { label: "ISS 420 km", altitudeKm: 420 },
  { label: "GPS", altitudeKm: 26_560 - R_EARTH_M / 1_000 },
  { label: "GEO", altitudeKm: GEO_ALTITUDE_KM },
  { label: "Lunar distance", altitudeKm: 384_400 - R_EARTH_M / 1_000 },
];

export const DEFAULT_SCENARIO: Scenario = {
  fromAltitudeKm: 300,
  fromInclinationDeg: 28.5,
  toAltitudeKm: GEO_ALTITUDE_KM,
  toInclinationDeg: 0,
  raanDeg: 0,
  rbKm: 100_000,
  selected: "plane-combined",
};

export const SCENARIO_PRESETS: { label: string; scenario: Scenario }[] = [
  { label: "LEO 28.5° → GEO", scenario: DEFAULT_SCENARIO },
  {
    label: "LEO → lunar distance",
    scenario: {
      ...DEFAULT_SCENARIO,
      fromInclinationDeg: 0,
      toAltitudeKm: 384_400 - R_EARTH_M / 1_000,
      rbKm: 768_800,
      selected: "bi-elliptic",
    },
  },
  {
    label: "420 → 800 km",
    scenario: {
      ...DEFAULT_SCENARIO,
      fromAltitudeKm: 420,
      fromInclinationDeg: 51.64,
      toAltitudeKm: 800,
      toInclinationDeg: 51.64,
      rbKm: 12_000,
      selected: "hohmann",
    },
  },
];

const PARAMS: [keyof Omit<Scenario, "selected">, string][] = [
  ["fromAltitudeKm", "from"],
  ["fromInclinationDeg", "fromInc"],
  ["toAltitudeKm", "to"],
  ["toInclinationDeg", "toInc"],
  ["raanDeg", "raan"],
  ["rbKm", "rb"],
];

/** The scenario in a query string; missing or malformed values take the defaults. */
export function parseScenario(search: string): Scenario {
  const params = new URLSearchParams(search);
  const scenario: Scenario = { ...DEFAULT_SCENARIO };
  for (const [field, name] of PARAMS) {
    const raw = params.get(name);
    const value = raw === null || raw.trim() === "" ? Number.NaN : Number(raw);
    if (Number.isFinite(value)) scenario[field] = value;
  }
  const selected = params.get("sel");
  if (STRATEGIES.some((s) => s.key === selected)) scenario.selected = selected as StrategyKey;
  return scenario;
}

export function scenarioToSearch(scenario: Scenario): string {
  const params = new URLSearchParams();
  for (const [field, name] of PARAMS) params.set(name, String(scenario[field]));
  params.set("sel", scenario.selected);
  return `?${params.toString()}`;
}

export function radiusM(altitudeKm: number): number {
  return R_EARTH_M + altitudeKm * 1_000;
}

function orbits(scenario: Scenario) {
  return {
    initial: { radius_m: radiusM(scenario.fromAltitudeKm), inclination_deg: scenario.fromInclinationDeg },
    target: { radius_m: radiusM(scenario.toAltitudeKm), inclination_deg: scenario.toInclinationDeg },
  };
}

/** Every strategy, every time: the API explains the ones that do not apply. */
export function compareRequest(scenario: Scenario): CompareRequest {
  return {
    ...orbits(scenario),
    raan_deg: scenario.raanDeg,
    include_trajectory: true,
    strategies: [
      { kind: "hohmann", key: "hohmann" },
      { kind: "plane_change", key: "plane-separate", strategy: "separate" },
      { kind: "plane_change", key: "plane-combined", strategy: "combined_at_apoapsis" },
      { kind: "bi_elliptic", key: "bi-elliptic", intermediate_radius_m: scenario.rbKm * 1_000 },
    ],
  };
}

export function sweepRequest(scenario: Scenario): SweepRequest {
  return { ...orbits(scenario), points: 64 };
}
