/**
 * One-line summaries of tool calls for the calculation trace, e.g.
 * "300 km → 35,786 km · Δv 3,892.6 m/s · 5 h 16 min 30 s". They only reformat
 * what the tool returned; the full arguments and result are one click away.
 */
import { formatDeltaV } from "@/sim/format";
import type { ToolResult } from "./events";

type Json = Record<string, unknown>;

const num = (v: unknown, digits = 3) =>
  typeof v === "number" ? v.toLocaleString("en-US", { maximumFractionDigits: digits }) : "?";
const km = (v: unknown) => `${num(v)} km`;
const deg = (v: unknown) => `${num(v, 2)}°`;
const dv = (v: unknown) => (typeof v === "number" ? `Δv ${formatDeltaV(v)}` : "Δv ?");
const obj = (v: unknown): Json => (v && typeof v === "object" && !Array.isArray(v) ? (v as Json) : {});

export const TOOL_TITLES: Record<string, string> = {
  bi_elliptic_sweep: "Bi-elliptic sweep",
  bi_elliptic_transfer: "Bi-elliptic transfer",
  compare_transfers: "Compare transfers",
  convert_units: "Convert units",
  get_model_card: "Model card",
  hohmann_transfer: "Hohmann transfer",
  orbit_properties: "Orbit properties",
  plane_change_transfer: "Plane-change transfer",
  show_orbit: "Show orbit",
  show_transfer: "Show transfer",
  state_vector_to_elements: "State vector → elements",
};

export function toolTitle(name: string): string {
  return TOOL_TITLES[name] ?? name;
}

/** What was asked, from the arguments. */
export function argumentSummary(name: string, rawArgs: unknown): string {
  const a = obj(rawArgs);
  switch (name) {
    case "hohmann_transfer":
      return `${km(a.initial_altitude_km)} → ${km(a.target_altitude_km)}, i = ${deg(a.inclination_deg ?? 0)}`;
    case "plane_change_transfer":
    case "compare_transfers":
    case "bi_elliptic_sweep":
    case "show_transfer":
      return (
        `${km(a.initial_altitude_km)}, ${deg(a.initial_inclination_deg ?? 0)} → ` +
        `${km(a.target_altitude_km)}, ${deg(a.target_inclination_deg ?? 0)}`
      );
    case "bi_elliptic_transfer":
      return `${km(a.initial_altitude_km)} → ${km(a.target_altitude_km)} via r_b at ${km(a.intermediate_apoapsis_altitude_km)}`;
    case "orbit_properties":
    case "show_orbit":
      return `${num(a.periapsis_altitude_km)} × ${km(a.apoapsis_altitude_km)}, i = ${deg(a.inclination_deg ?? 0)}`;
    case "convert_units":
      return `${num(a.value, 6)} ${String(a.from_unit)} → ${String(a.to_unit)}`;
    case "state_vector_to_elements":
      return "ECI position and velocity";
    default:
      return "";
  }
}

/** What came back, from the result. */
export function resultSummary(name: string, result: ToolResult): string {
  if (!result.ok) return result.error?.split("\n")[0] ?? "Failed";
  const r = obj(result.result);
  switch (name) {
    case "hohmann_transfer":
    case "plane_change_transfer":
    case "bi_elliptic_transfer":
      return `${dv(r.delta_v_total_ms)} · ${String(r.time_of_flight ?? "")}`;
    case "compare_transfers": {
      const outcomes = Array.isArray(r.outcomes) ? r.outcomes.map(obj) : [];
      const best = outcomes.find((o) => o.key === r.lowest_delta_v);
      return best
        ? `${outcomes.length} strategies · lowest: ${String(best.strategy)}, ${dv(best.delta_v_total_ms)}`
        : `${outcomes.length} strategies, none computed`;
    }
    case "bi_elliptic_sweep": {
      const baseline = obj(r.baseline);
      const best = obj(r.lowest_delta_v);
      return `baseline ${dv(baseline.delta_v_total_ms)} · best sampled ${dv(best.delta_v_total_ms)}`;
    }
    case "orbit_properties":
      return `period ${String(r.period ?? "?")} · e = ${num(r.eccentricity, 6)}`;
    case "convert_units":
      return `${num(r.result, 6)} ${String(r.to_unit)}`;
    case "state_vector_to_elements":
      return `a = ${km(r.semi_major_axis_km)} · e = ${num(r.eccentricity, 6)} · i = ${deg(r.inclination_deg)}`;
    case "get_model_card":
      return "constants, assumptions and validity limits";
    case "show_orbit":
    case "show_transfer":
      return "ready to open in the 3D view";
    default:
      return "done";
  }
}
