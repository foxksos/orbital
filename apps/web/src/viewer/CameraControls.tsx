"use client";

import { useFrame, useThree } from "@react-three/fiber";
import { useEffect, useMemo } from "react";
import { Vector3 } from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import type { CameraMode } from "@/sim/view";
import { EARTH_RADIUS_SCENE } from "./Earth";

const EARTH_VIEW = new Vector3(0.55, 0.42, 0.72).normalize().multiplyScalar(26);
const GEO_VIEW = new Vector3(0.62, 0.38, 0.69).normalize().multiplyScalar(150);
const FOLLOW_DISTANCE = 2.6; // scene units: 2,600 km from the satellite

/**
 * Orbit controls around the view's origin: the Earth's center, or in follow
 * mode the selected satellite (the frame loop shifts the world to keep it at
 * the origin, a floating origin for close-ups).
 */
export function CameraControls({
  mode,
  followId,
  positionOf,
}: {
  mode: CameraMode;
  /** The followed satellite, in follow mode. */
  followId: string | null;
  /** Scene position of a satellite relative to the Earth's center. */
  positionOf: (id: string) => Vector3 | null;
}) {
  const { camera, gl } = useThree();
  const controls = useMemo(() => new OrbitControls(camera, gl.domElement), [camera, gl]);

  useEffect(() => {
    controls.enableDamping = true;
    controls.dampingFactor = 0.08;
    controls.enablePan = false;
    controls.maxDistance = 600;
    return () => controls.dispose();
  }, [controls]);

  useEffect(() => {
    controls.target.set(0, 0, 0);
    if (mode === "follow") {
      const satellite = followId ? positionOf(followId) : null;
      const outward = satellite ? satellite.clone().normalize() : new Vector3(1, 0, 0);
      // Behind and above the satellite, looking back at it with the Earth beyond.
      camera.position.copy(outward.multiplyScalar(FOLLOW_DISTANCE).add(new Vector3(0, 0.9, 0)));
      controls.minDistance = 0.05;
    } else {
      camera.position.copy(mode === "geo" ? GEO_VIEW : EARTH_VIEW);
      controls.minDistance = EARTH_RADIUS_SCENE * 1.12;
    }
    controls.update();
    // Reframe only when the mode or the followed satellite changes.
  }, [mode, followId, camera, controls, positionOf]);

  useFrame(() => controls.update());
  return null;
}
