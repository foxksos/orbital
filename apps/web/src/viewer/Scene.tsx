"use client";

import { type ThreeEvent, useFrame } from "@react-three/fiber";
import { type RefObject, Suspense, useCallback, useMemo, useRef, useState } from "react";
import { type Group, type Mesh, type PointLight, Vector3 } from "three";
import { earthRotationY, eciToScene } from "@/physics/frames";
import { stateAtTime } from "@/physics/kepler";
import { gmstRad } from "@/physics/time";
import { useSimulation } from "@/sim/context";
import { liveStates } from "@/sim/live";
import type { Preset, SatelliteDef } from "@/sim/presets";
import { useView } from "@/sim/view";
import { color } from "@/styles/tokens";
import { CameraControls } from "./CameraControls";
import { AXES, EciAxes } from "./EciAxes";
import { EARTH_RADIUS_SCENE, Earth, EarthPlaceholder } from "./Earth";
import { segmentHitsSphere } from "./geometry";
import { OrbitPath } from "./OrbitPath";
import { Starfield } from "./Starfield";

/** Apparent marker radius as a fraction of the camera distance (≈ constant pixel size). */
const MARKER_SCALE = 0.0045;

export interface ActiveSatellite {
  def: SatelliteDef;
  preset: Preset;
}

export function activeSatellites(presets: Preset[], active: string[]): ActiveSatellite[] {
  return presets
    .filter((p) => active.includes(p.id))
    .flatMap((preset) => preset.satellites.map((def) => ({ def, preset })));
}

/**
 * The 3D scene. One frame loop advances the clock, then places the Earth,
 * the satellites, the floating origin and the labels, so everything on screen
 * belongs to the same instant.
 */
export function Scene({ labels }: { labels: RefObject<Map<string, HTMLElement>> }) {
  const { clock, presets } = useSimulation();
  const { active, selectedSatelliteId, cameraMode, showAxes, select } = useView();
  const satellites = useMemo(() => activeSatellites(presets, active), [presets, active]);

  const world = useRef<Group>(null);
  const earth = useRef<Mesh>(null);
  const ring = useRef<Mesh>(null);
  const markers = useRef(new Map<string, Mesh>());
  /** Scene positions relative to the Earth's center, by satellite or axis id. */
  const [positions] = useState(
    () =>
      new Map<string, Vector3>(
        AXES.map((axis) => [axis.id, new Vector3(...eciToScene(axis.eci))]),
      ),
  );
  const [scratch] = useState(() => ({ v: new Vector3(), w: new Vector3() }));

  const positionOf = useCallback((id: string) => positions.get(id) ?? null, [positions]);
  const followId = cameraMode === "follow" ? selectedSatelliteId : null;

  useFrame(({ camera, size }, delta) => {
    const sim = clock.getState();
    sim.advance(delta);
    const { epochMs, elapsedS } = clock.getState();

    if (earth.current) earth.current.rotation.y = earthRotationY(gmstRad(epochMs + elapsedS * 1_000));

    for (const { def, preset } of satellites) {
      const orbit = preset.orbits.find((o) => o.id === def.orbitId)!;
      const state = stateAtTime(orbit.elements, def.meanAnomalyAtEpoch, elapsedS);
      liveStates.set(def.id, state);
      let p = positions.get(def.id);
      if (!p) positions.set(def.id, (p = new Vector3()));
      p.set(...eciToScene(state.position_m));
    }

    // Floating origin: keep the followed satellite at the origin.
    const followed = followId ? positionOf(followId) : null;
    if (world.current) {
      if (followed) world.current.position.copy(followed).negate();
      else world.current.position.set(0, 0, 0);
    }
    const origin = world.current?.position ?? scratch.w.set(0, 0, 0);

    for (const [id, mesh] of markers.current) {
      const p = positions.get(id);
      if (!p) continue;
      mesh.position.copy(p);
      const distance = camera.position.distanceTo(scratch.v.copy(p).add(origin));
      mesh.scale.setScalar(Math.max(distance * MARKER_SCALE, 1e-4));
    }
    if (ring.current) {
      const p = selectedSatelliteId ? positions.get(selectedSatelliteId) : undefined;
      ring.current.visible = Boolean(p) && markers.current.has(selectedSatelliteId ?? "");
      if (p) {
        ring.current.position.copy(p);
        const distance = camera.position.distanceTo(scratch.v.copy(p).add(origin));
        ring.current.scale.setScalar(Math.max(distance * MARKER_SCALE * 2.4, 1e-4));
        ring.current.quaternion.copy(camera.quaternion);
      }
    }

    for (const [id, el] of labels.current) {
      const p = positions.get(id);
      if (!p) {
        el.style.visibility = "hidden";
        continue;
      }
      const at = scratch.v.copy(p).add(origin);
      const hidden = segmentHitsSphere(camera.position, at, origin, EARTH_RADIUS_SCENE * 0.995);
      at.project(camera);
      if (hidden || at.z > 1) {
        el.style.visibility = "hidden";
        continue;
      }
      const x = (at.x * 0.5 + 0.5) * size.width;
      const y = (-at.y * 0.5 + 0.5) * size.height;
      el.style.transform = `translate(${x.toFixed(1)}px, ${y.toFixed(1)}px)`;
      el.style.visibility = "visible";
    }
  });

  const register = (id: string) => (mesh: Mesh | null) => {
    if (mesh) markers.current.set(id, mesh);
    else markers.current.delete(id);
  };
  const onPick = (id: string) => (event: ThreeEvent<MouseEvent>) => {
    event.stopPropagation();
    select(id);
  };
  const orbits = presets
    .filter((p) => active.includes(p.id))
    .flatMap((p) => p.orbits.map((o) => ({ ...o, color: p.color })));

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
        {showAxes && <EciAxes />}
        {orbits.map((o) => (
          <OrbitPath key={o.id} elements={o.elements} color={o.color} />
        ))}
        {satellites.map(({ def, preset }) => (
          <mesh key={def.id} ref={register(def.id)} onClick={onPick(def.id)}>
            <sphereGeometry args={[1, 16, 12]} />
            <meshBasicMaterial color={preset.color} />
          </mesh>
        ))}
        <mesh ref={ring} visible={false}>
          <ringGeometry args={[0.78, 1, 48]} />
          <meshBasicMaterial color={color.textPrimary} transparent opacity={0.9} depthTest={false} />
        </mesh>
      </group>
      <CameraControls mode={cameraMode} followId={followId} positionOf={positionOf} />
    </>
  );
}

/**
 * A light at the camera (no falloff): every surface facing the viewer is lit,
 * so shading shows shape and never suggests a day side the model does not compute.
 */
function CameraHeadlight() {
  const light = useRef<PointLight>(null);
  useFrame(({ camera }) => light.current?.position.copy(camera.position));
  return <pointLight ref={light} intensity={1.5} decay={0} />;
}
