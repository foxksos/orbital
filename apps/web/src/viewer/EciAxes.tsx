"use client";

import { useMemo } from "react";
import { BufferAttribute, BufferGeometry } from "three";
import { eciToScene } from "@/physics/frames";
import { color } from "@/styles/tokens";

/** Length of the drawn ECI axes, meters. */
export const AXIS_LENGTH_M = 14_000e3;

export const AXES = [
  { id: "axis:x", text: "X  ♈ vernal equinox", eci: [AXIS_LENGTH_M, 0, 0] },
  { id: "axis:y", text: "Y", eci: [0, AXIS_LENGTH_M, 0] },
  { id: "axis:z", text: "Z  north pole", eci: [0, 0, AXIS_LENGTH_M] },
] as const;

/** The inertial frame's axes, so motion can be read against them. */
export function EciAxes() {
  const geometry = useMemo(() => {
    const positions = new Float32Array(AXES.length * 6);
    AXES.forEach((axis, k) => positions.set([0, 0, 0, ...eciToScene(axis.eci)], 6 * k));
    const g = new BufferGeometry();
    g.setAttribute("position", new BufferAttribute(positions, 3));
    return g;
  }, []);
  return (
    <lineSegments geometry={geometry}>
      <lineBasicMaterial color={color.textMuted} transparent opacity={0.8} />
    </lineSegments>
  );
}
