"use client";

import { useMemo } from "react";
import { BufferAttribute, BufferGeometry } from "three";
import { seededRandom } from "./geometry";

const STARS = 1800;
const RADIUS = 20_000; // scene units: far beyond any orbit

/**
 * Decorative background: uniformly scattered points, not a star catalog.
 * Fixed seed, so the sky is the same on every load.
 */
export function Starfield() {
  const geometry = useMemo(() => {
    const random = seededRandom(1977);
    const positions = new Float32Array(STARS * 3);
    for (let k = 0; k < STARS; k++) {
      const z = 2 * random() - 1;
      const phi = 2 * Math.PI * random();
      const s = Math.sqrt(1 - z * z);
      positions.set([RADIUS * s * Math.cos(phi), RADIUS * z, RADIUS * s * Math.sin(phi)], 3 * k);
    }
    const g = new BufferGeometry();
    g.setAttribute("position", new BufferAttribute(positions, 3));
    return g;
  }, []);
  return (
    <points geometry={geometry}>
      <pointsMaterial
        color="#c4cfdd"
        size={1.4}
        sizeAttenuation={false}
        transparent
        opacity={0.55}
        depthWrite={false}
      />
    </points>
  );
}
