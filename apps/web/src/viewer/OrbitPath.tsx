"use client";

import { useMemo } from "react";
import { useOrbitSample } from "@/lib/api/orbits";
import { eciPathToScene } from "@/physics/frames";
import type { OrbitElements } from "@/physics/kepler";
import { Polyline } from "./Polyline";

/** An orbit as the backend samples it. */
export function OrbitPath({ elements, color }: { elements: OrbitElements; color: string }) {
  const { data } = useOrbitSample(elements);
  const points = useMemo(() => (data ? eciPathToScene(data.polyline.positions_m) : null), [data]);
  return <Polyline points={points} color={color} />;
}
