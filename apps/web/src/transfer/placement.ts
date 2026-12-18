/** Where the frame loop puts the spacecraft, and what telemetry reads. */
import { Vector3 } from "three";
import { eciToScene } from "@/physics/frames";
import { spacecraftLive } from "./live";
import { spacecraftAt, type TrajectoryView } from "./trajectory";

export const SPACECRAFT_ID = "spacecraft";

/**
 * Update the spacecraft's scene position (relative to the Earth's center) and
 * its live state at ``tS``. Without a trajectory (a new scenario is still
 * computing, or the strategy does not apply) the spacecraft is removed, so no
 * marker or telemetry lingers from the previous transfer.
 */
export function placeSpacecraft(
  positions: Map<string, Vector3>,
  view: TrajectoryView | null,
  tS: number,
): Vector3 | null {
  if (!view) {
    positions.delete(SPACECRAFT_ID);
    spacecraftLive.state = null;
    spacecraftLive.phase = null;
    return null;
  }
  const { state, phase } = spacecraftAt(view, tS);
  spacecraftLive.state = state;
  spacecraftLive.phase = phase;
  let p = positions.get(SPACECRAFT_ID);
  if (!p) positions.set(SPACECRAFT_ID, (p = new Vector3()));
  return p.set(...eciToScene(state.position_m));
}
