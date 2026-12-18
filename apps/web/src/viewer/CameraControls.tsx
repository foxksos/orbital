"use client";

import { useFrame, useThree } from "@react-three/fiber";
import { useEffect, useMemo } from "react";
import { Vector3 } from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { EARTH_RADIUS_SCENE } from "./Earth";

/** How the camera frames the scene: from a distance around the Earth, or close to a body. */
export type Framing = { kind: "orbit"; distance: number } | { kind: "follow"; id: string };

const VIEW_DIRECTION = new Vector3(0.55, 0.42, 0.72).normalize();
const FOLLOW_DISTANCE = 2.6; // scene units: 2,600 km from the followed body

/**
 * Orbit controls around the view's origin: the Earth's center, or when
 * following, the followed body (the frame loop shifts the world to keep it at
 * the origin, a floating origin for close-ups). The camera is reframed only
 * when ``frameKey`` changes, so the user's own camera moves are kept.
 */
export function CameraControls({
  framing,
  frameKey,
  positionOf,
}: {
  framing: Framing;
  frameKey: string;
  /** Scene position of a body relative to the Earth's center. */
  positionOf: (id: string) => Vector3 | null;
}) {
  const { camera, gl } = useThree();
  const controls = useMemo(() => new OrbitControls(camera, gl.domElement), [camera, gl]);

  useEffect(() => {
    controls.enableDamping = true;
    controls.dampingFactor = 0.08;
    controls.enablePan = false;
    controls.maxDistance = 2_000;
    return () => controls.dispose();
  }, [controls]);

  useEffect(() => {
    controls.target.set(0, 0, 0);
    if (framing.kind === "follow") {
      const body = positionOf(framing.id);
      const outward = body ? body.clone().normalize() : new Vector3(1, 0, 0);
      // Behind and above the body, looking back at it with the Earth beyond.
      camera.position.copy(outward.multiplyScalar(FOLLOW_DISTANCE).add(new Vector3(0, 0.9, 0)));
      controls.minDistance = 0.05;
    } else {
      camera.position.copy(VIEW_DIRECTION).multiplyScalar(framing.distance);
      controls.minDistance = EARTH_RADIUS_SCENE * 1.12;
    }
    controls.update();
    // Reframe only when the key changes.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [frameKey]);

  useFrame(() => controls.update());
  return null;
}
