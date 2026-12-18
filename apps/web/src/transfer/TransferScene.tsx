"use client";

import { useFrame } from "@react-three/fiber";
import { type RefObject, Suspense, useCallback, useMemo, useRef, useState } from "react";
import { ArrowHelper, Color, type Group, type Mesh, type PointLight, Vector3 } from "three";
import { earthRotationY, eciPathToScene, eciToScene } from "@/physics/frames";
import { gmstRad } from "@/physics/time";
import { useSimulation } from "@/sim/context";
import { color } from "@/styles/tokens";
import { CameraControls, type Framing } from "@/viewer/CameraControls";
import { Earth, EarthPlaceholder } from "@/viewer/Earth";
import { placeLabel } from "@/viewer/labels";
import { Polyline } from "@/viewer/Polyline";
import { Starfield } from "@/viewer/Starfield";
import { spacecraftLive } from "./live";
import { type BurnGroup, spacecraftAt, type TrajectoryView } from "./trajectory";

export type TransferCamera = "fit" | "earth" | "follow";
export const SPACECRAFT_ID = "spacecraft";

const MARKER_SCALE = 0.0045;
const ARROW_SCALE = 0.075;

export interface TransferSceneProps {
  /** ECI polylines from the API (meters). */
  initialOrbit: number[][] | null;
  targetOrbit: number[][] | null;
  transferArcs: number[][][];
  view: TrajectoryView | null;
  groups: BurnGroup[];
  camera: TransferCamera;
  /** Distance (scene units) that frames the whole scenario. */
  fitDistance: number;
  frameKey: string;
  labels: RefObject<Map<string, HTMLElement>>;
}

/** The transfer in 3D: one frame loop moves the clock, the Earth, the spacecraft and labels. */
export function TransferScene(props: TransferSceneProps) {
  const { initialOrbit, targetOrbit, transferArcs, view, groups, camera: mode, fitDistance, frameKey, labels } = props;
  const { clock } = useSimulation();
  const world = useRef<Group>(null);
  const earth = useRef<Mesh>(null);
  const craft = useRef<Mesh>(null);
  const ring = useRef<Mesh>(null);
  const burnMarkers = useRef(new Map<number, Mesh>());
  const [positions] = useState(() => new Map<string, Vector3>());
  const [scratch] = useState(() => ({ v: new Vector3(), d: new Vector3() }));

  const lines = useMemo(
    () => ({
      initial: initialOrbit ? eciPathToScene(initialOrbit) : null,
      target: targetOrbit ? eciPathToScene(targetOrbit) : null,
      arcs: transferArcs.map((arc) => eciPathToScene(arc)),
    }),
    [initialOrbit, targetOrbit, transferArcs],
  );

  // One arrow per burn, pointing along its Δv; burns at one instant share a place.
  const arrows = useMemo(() => {
    const maxDv = Math.max(1, ...groups.flatMap((g) => g.burns.map((b) => b.burn.delta_v_ms)));
    return groups.flatMap((group, g) =>
      group.burns
        .filter(({ burn }) => burn.delta_v_ms > 0)
        .map(({ burn }) => {
          const [dx = 0, dy = 0, dz = 0] = burn.delta_v_vector_ms;
          const direction = new Vector3(...eciToScene([dx, dy, dz])).normalize();
          const arrow = new ArrowHelper(direction, new Vector3(), 1, new Color(color.burn), 0.3, 0.15);
          return { group: g, relative: 0.45 + 0.55 * (burn.delta_v_ms / maxDv), arrow };
        }),
    );
  }, [groups]);

  const burnPositions = useMemo(() => groups.map((g) => new Vector3(...eciToScene(g.positionM))), [groups]);
  const positionOf = useCallback((id: string) => positions.get(id) ?? null, [positions]);

  useFrame(({ camera, size }, delta) => {
    clock.getState().advance(delta);
    const { epochMs, elapsedS } = clock.getState();
    if (earth.current) earth.current.rotation.y = earthRotationY(gmstRad(epochMs + elapsedS * 1_000));

    let p = positions.get(SPACECRAFT_ID);
    if (view) {
      const { state, phase } = spacecraftAt(view, elapsedS);
      spacecraftLive.state = state;
      spacecraftLive.phase = phase;
      if (!p) positions.set(SPACECRAFT_ID, (p = new Vector3()));
      p.set(...eciToScene(state.position_m));
    }
    burnPositions.forEach((bp, k) => positions.set(`burn:${k}`, bp));

    const origin = world.current?.position;
    if (!origin) return;
    if (mode === "follow" && p) origin.copy(p).negate();
    else origin.set(0, 0, 0);

    const sizeAt = (local: Vector3) => camera.position.distanceTo(scratch.v.copy(local).add(origin));
    if (craft.current && ring.current) {
      craft.current.visible = ring.current.visible = Boolean(p);
      if (p) {
        const s = Math.max(sizeAt(p) * MARKER_SCALE, 1e-4);
        craft.current.position.copy(p);
        craft.current.scale.setScalar(s);
        ring.current.position.copy(p);
        ring.current.scale.setScalar(s * 2.4);
        ring.current.quaternion.copy(camera.quaternion);
      }
    }
    for (const [k, mesh] of burnMarkers.current) {
      const bp = burnPositions[k];
      if (!bp) continue;
      mesh.position.copy(bp);
      mesh.scale.setScalar(Math.max(sizeAt(bp) * MARKER_SCALE * 1.3, 1e-4));
    }
    for (const { group, relative, arrow } of arrows) {
      const bp = burnPositions[group];
      if (!bp) continue;
      const length = sizeAt(bp) * ARROW_SCALE * relative;
      arrow.position.copy(bp);
      arrow.setLength(length, length * 0.28, length * 0.14);
    }
    for (const [id, el] of labels.current) {
      placeLabel(el, positions.get(id), origin, camera, size, scratch.d);
    }
  });

  const framing: Framing =
    mode === "follow" ? { kind: "follow", id: SPACECRAFT_ID } : { kind: "orbit", distance: mode === "earth" ? 26 : fitDistance };

  return (
    <>
      <color attach="background" args={[color.canvas]} />
      <ambientLight intensity={0.55} />
      <CameraHeadlight />
      <Starfield />
      <group ref={world}>
        <Suspense fallback={<EarthPlaceholder ref={earth} />}>
          <Earth ref={earth} />
        </Suspense>
        <Polyline points={lines.initial} color={color.orbitInitial} />
        <Polyline points={lines.target} color={color.orbitTarget} />
        {lines.arcs.map((arc, k) => (
          <Polyline key={k} points={arc} color={color.orbitTransfer} width={2.5} />
        ))}
        {groups.map((_, k) => (
          <mesh
            key={k}
            ref={(mesh) => {
              if (mesh) burnMarkers.current.set(k, mesh);
              else burnMarkers.current.delete(k);
            }}
          >
            <octahedronGeometry args={[1, 0]} />
            <meshBasicMaterial color={color.burn} />
          </mesh>
        ))}
        {arrows.map(({ arrow }, k) => (
          <primitive key={k} object={arrow} />
        ))}
        <mesh ref={craft} visible={false}>
          <sphereGeometry args={[1, 16, 12]} />
          <meshBasicMaterial color={color.textPrimary} />
        </mesh>
        <mesh ref={ring} visible={false}>
          <ringGeometry args={[0.78, 1, 48]} />
          <meshBasicMaterial color={color.textPrimary} transparent opacity={0.9} depthTest={false} />
        </mesh>
      </group>
      <CameraControls framing={framing} frameKey={`${mode}:${frameKey}`} positionOf={positionOf} />
    </>
  );
}

/** A light at the camera (no falloff): shape without a false day side. */
function CameraHeadlight() {
  const light = useRef<PointLight>(null);
  useFrame(({ camera }) => light.current?.position.copy(camera.position));
  return <pointLight ref={light} intensity={1.5} decay={0} />;
}
