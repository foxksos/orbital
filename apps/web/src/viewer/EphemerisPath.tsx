"use client";

import { useFrame, useThree } from "@react-three/fiber";
import { useEffect, useMemo, useRef } from "react";
import type { InterleavedBufferAttribute } from "three";
import { Line2 } from "three/addons/lines/Line2.js";
import { LineGeometry } from "three/addons/lines/LineGeometry.js";
import { LineMaterial } from "three/addons/lines/LineMaterial.js";
import { type Ephemeris, orbitArc, secondsInto } from "@/physics/teme";
import { useSimulation } from "@/sim/context";
import { simTimeMs } from "@/sim/real";

/** Points per arc at most (a Molniya revolution at four points per sample needs about 1,800). */
const CAPACITY = 2_048;
/** Points per ephemeris interval: the arc follows the interpolated motion, not straight chords. */
const PER_STEP = 4;

/**
 * A real satellite's orbit: one revolution centered on where it is now, from
 * its ephemeris. Redrawn as the clock moves (an SGP4 orbit turns slowly, so
 * a fixed ellipse would drift from the satellite); the line's buffer is
 * allocated once and rewritten in place.
 */
export function EphemerisPath({
  ephemeris,
  periodS,
  color,
  width = 2,
  opacity = 0.9,
}: {
  ephemeris: Ephemeris;
  periodS: number;
  color: string;
  width?: number;
  opacity?: number;
}) {
  const { clock } = useSimulation();
  const size = useThree((s) => s.size);
  const points = useMemo(() => new Float32Array(3 * CAPACITY), []);
  const line = useMemo(() => {
    const geometry = new LineGeometry();
    geometry.setPositions(new Float32Array(3 * CAPACITY));
    const l = new Line2(
      geometry,
      new LineMaterial({ color, linewidth: width, worldUnits: false, transparent: true, opacity }),
    );
    l.frustumCulled = false; // the bounding sphere is not recomputed as the arc moves
    l.visible = false;
    return l;
  }, [color, width, opacity]);
  const drawn = useRef<{ s: number; ephemeris: Ephemeris; line: Line2 } | null>(null);

  useFrame(() => {
    const s = secondsInto(ephemeris, simTimeMs(clock.getState()));
    const last = drawn.current;
    const same = last && last.ephemeris === ephemeris && last.line === line;
    if (same && Math.abs(s - last.s) < ephemeris.stepS / PER_STEP) return;
    drawn.current = { s, ephemeris, line };
    const count = orbitArc(ephemeris, s, periodS, PER_STEP, points);
    line.visible = count >= 2;
    if (count < 2) return;
    // Line2 draws segments: segment k runs from point k to point k + 1.
    const buffer = (line.geometry.attributes.instanceStart as InterleavedBufferAttribute).data;
    const segments = buffer.array as Float32Array;
    for (let k = 0; k < count - 1; k++) {
      segments.set(points.subarray(3 * k, 3 * k + 6), 6 * k);
    }
    buffer.needsUpdate = true;
    line.geometry.instanceCount = count - 1;
  });

  useEffect(() => {
    line.material.resolution.set(size.width, size.height);
  }, [line, size]);
  useEffect(
    () => () => {
      line.geometry.dispose();
      line.material.dispose();
    },
    [line],
  );
  return <primitive object={line} />;
}
