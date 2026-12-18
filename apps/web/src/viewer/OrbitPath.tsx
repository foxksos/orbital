"use client";

import { useThree } from "@react-three/fiber";
import { useEffect, useMemo } from "react";
import { Line2 } from "three/addons/lines/Line2.js";
import { LineGeometry } from "three/addons/lines/LineGeometry.js";
import { LineMaterial } from "three/addons/lines/LineMaterial.js";
import { useOrbitSample } from "@/lib/api/orbits";
import { eciPathToScene } from "@/physics/frames";
import type { OrbitElements } from "@/physics/kepler";

/** An orbit as the backend samples it, drawn 2 px wide whatever the zoom. */
export function OrbitPath({ elements, color }: { elements: OrbitElements; color: string }) {
  const { data } = useOrbitSample(elements);
  const size = useThree((s) => s.size);
  const line = useMemo(() => {
    const material = new LineMaterial({
      color,
      linewidth: 2,
      worldUnits: false,
      transparent: true,
      opacity: 0.9,
    });
    return new Line2(new LineGeometry(), material);
  }, [color]);

  useEffect(() => {
    if (!data) return;
    line.geometry.setPositions(eciPathToScene(data.polyline.positions_m));
    line.computeLineDistances();
  }, [data, line]);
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

  return data ? <primitive object={line} /> : null;
}
