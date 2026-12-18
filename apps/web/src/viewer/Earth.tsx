"use client";

import { useLoader } from "@react-three/fiber";
import { type Ref, useLayoutEffect } from "react";
import { type Mesh, SRGBColorSpace, TextureLoader } from "three";
import { R_EARTH_M } from "@/physics/constants";
import { SCENE_UNIT_M } from "@/physics/frames";

/**
 * NASA Blue Marble (topography and bathymetry), equirectangular 4096 × 2048.
 * Provenance: public/textures/README.md.
 */
export const EARTH_TEXTURE_URL = "/textures/earth-blue-marble.jpg";
export const EARTH_RADIUS_SCENE = R_EARTH_M / SCENE_UNIT_M;

/**
 * A spherical Earth (radius R⊕; oblateness not drawn). The frame loop sets
 * its rotation to Greenwich mean sidereal time. Shading comes from a light at
 * the camera, so it never suggests a day/night side the model does not compute.
 */
export function Earth({ ref }: { ref: Ref<Mesh> }) {
  const map = useLoader(TextureLoader, EARTH_TEXTURE_URL);
  useLayoutEffect(() => {
    map.colorSpace = SRGBColorSpace;
    map.anisotropy = 8;
    map.needsUpdate = true;
  }, [map]);
  return (
    <mesh ref={ref}>
      <sphereGeometry args={[EARTH_RADIUS_SCENE, 128, 64]} />
      <meshLambertMaterial map={map} />
    </mesh>
  );
}

/** Shown while the texture loads, so orbits are visible at once. */
export function EarthPlaceholder({ ref }: { ref: Ref<Mesh> }) {
  return (
    <mesh ref={ref}>
      <sphereGeometry args={[EARTH_RADIUS_SCENE, 64, 32]} />
      <meshLambertMaterial color="#1a2a40" />
    </mesh>
  );
}
