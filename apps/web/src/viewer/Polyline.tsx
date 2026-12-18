"use client";

import { useThree } from "@react-three/fiber";
import { useEffect, useMemo } from "react";
import { Line2 } from "three/addons/lines/Line2.js";
import { LineGeometry } from "three/addons/lines/LineGeometry.js";
import { LineMaterial } from "three/addons/lines/LineMaterial.js";

/** A line through scene points ([x, y, z, …]), a constant ``width`` pixels wide. */
export function Polyline({
  points,
  color,
  width = 2,
  opacity = 0.9,
}: {
  points: Float32Array | null;
  color: string;
  width?: number;
  opacity?: number;
}) {
  const size = useThree((s) => s.size);
  const line = useMemo(
    () =>
      new Line2(
        new LineGeometry(),
        new LineMaterial({ color, linewidth: width, worldUnits: false, transparent: true, opacity }),
      ),
    [color, width, opacity],
  );
  useEffect(() => {
    if (!points || points.length < 6) return;
    line.geometry.setPositions(points);
    line.computeLineDistances();
  }, [points, line]);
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
  return points && points.length >= 6 ? <primitive object={line} /> : null;
}
