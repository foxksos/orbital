/**
 * Where the spacecraft is during a transfer, for animation and telemetry.
 *
 * The API gives each coast arc's orbital elements and start time and each
 * burn's place; the spacecraft rides those conics with the Kepler animator
 * (held to the golden vectors), then stays on the target orbit after arrival.
 */
import type { TransferResult } from "./data";
import { DEG } from "@/physics/constants";
import {
  meanAnomalyFromTrue,
  type OrbitElements,
  type OrbitState,
  orbitalPeriod,
  stateAtTime,
  type Vec3,
} from "@/physics/kepler";

export type { TransferResult };
export type BurnOut = TransferResult["burns"][number];

interface Segment {
  startS: number;
  durationS: number;
  elements: OrbitElements;
  meanAnomalyAtStart: number;
}

export interface TrajectoryView {
  coasts: Segment[];
  timeOfFlightS: number;
  /** The target orbit, entered at the last burn. */
  final: Segment;
}

export type Phase = { kind: "coast"; index: number; count: number } | { kind: "arrived" };

const SAME_TIME_S = 1e-6;

/** The argument of latitude (radians) of the burn(s) at ``timeS``. */
function latitudeArgAt(burns: BurnOut[], timeS: number): number {
  const burn = [...burns].reverse().find((b) => Math.abs(b.time_s - timeS) < SAME_TIME_S);
  if (!burn) throw new Error(`no burn at t = ${timeS} s`);
  return burn.argument_of_latitude_deg * DEG;
}

export function trajectoryView(
  result: TransferResult,
  target: { radius_m: number; inclination_deg: number },
  raanDeg: number,
): TrajectoryView {
  const coasts = result.coasts.map((coast) => {
    const u = latitudeArgAt(result.burns, coast.start_time_s);
    const nu = u - coast.elements.arg_periapsis_deg * DEG;
    return {
      startS: coast.start_time_s,
      durationS: coast.duration_s,
      elements: coast.elements,
      meanAnomalyAtStart: meanAnomalyFromTrue(nu, coast.elements.eccentricity),
    };
  });
  const lastBurn = result.burns[result.burns.length - 1]!;
  return {
    coasts,
    timeOfFlightS: result.time_of_flight_s,
    final: {
      startS: result.time_of_flight_s,
      durationS: Number.POSITIVE_INFINITY,
      elements: {
        semi_major_axis_m: target.radius_m,
        eccentricity: 0,
        inclination_deg: target.inclination_deg,
        raan_deg: raanDeg,
        arg_periapsis_deg: 0,
      },
      // Circular orbit counted from the node: mean anomaly = argument of latitude.
      meanAnomalyAtStart: lastBurn.argument_of_latitude_deg * DEG,
    },
  };
}

/** Spacecraft state ``tS`` seconds after the first burn. */
export function spacecraftAt(view: TrajectoryView, tS: number): { state: OrbitState; phase: Phase } {
  const t = Math.max(0, tS);
  const index = view.coasts.findIndex((c) => t <= c.startS + c.durationS);
  if (t <= view.timeOfFlightS && index >= 0) {
    const coast = view.coasts[index]!;
    return {
      state: stateAtTime(coast.elements, coast.meanAnomalyAtStart, t - coast.startS),
      phase: { kind: "coast", index, count: view.coasts.length },
    };
  }
  const final = view.final;
  return {
    state: stateAtTime(final.elements, final.meanAnomalyAtStart, t - final.startS),
    phase: { kind: "arrived" },
  };
}

/** How long to animate: the flight plus a little of the target orbit. */
export function animationWindowS(view: TrajectoryView): number {
  const targetPeriod = orbitalPeriod(view.final.elements.semi_major_axis_m);
  return view.timeOfFlightS > 0 ? view.timeOfFlightS * 1.15 : targetPeriod;
}

export interface BurnGroup {
  timeS: number;
  positionM: Vec3;
  burns: { number: number; burn: BurnOut }[];
}

/** Burns at the same instant (and place) share one marker and one label. */
export function burnGroups(result: TransferResult): BurnGroup[] {
  const groups: BurnGroup[] = [];
  result.burns.forEach((burn, k) => {
    const last = groups[groups.length - 1];
    if (last && Math.abs(last.timeS - burn.time_s) < SAME_TIME_S) {
      last.burns.push({ number: k + 1, burn });
    } else {
      const [x = Number.NaN, y = Number.NaN, z = Number.NaN] = burn.position_m;
      groups.push({ timeS: burn.time_s, positionM: [x, y, z], burns: [{ number: k + 1, burn }] });
    }
  });
  return groups;
}

/** Δv already spent at ``tS`` (burns at or before it). */
export function deltaVSpentMs(result: TransferResult, tS: number): number {
  return result.burns
    .filter((b) => b.time_s <= tS + SAME_TIME_S)
    .reduce((sum, b) => sum + b.delta_v_ms, 0);
}
