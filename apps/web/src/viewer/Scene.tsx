"use client";

import { type ThreeEvent, useFrame } from "@react-three/fiber";
import { type RefObject, Suspense, useCallback, useMemo, useRef, useState } from "react";
import { type Group, type Mesh, type PointLight, Vector3 } from "three";
import { earthRotationY, eciToScene, temeKmToScene } from "@/physics/frames";
import { stateAtTime } from "@/physics/kepler";
import { stateAt } from "@/physics/teme";
import { gmstRad } from "@/physics/time";
import { useSimulation } from "@/sim/context";
import { liveReal, liveStates } from "@/sim/live";
import type { Preset, SatelliteDef } from "@/sim/presets";
import { noradOf, realId, useRealSatelliteData } from "@/sim/real";
import { useView } from "@/sim/view";
import { color } from "@/styles/tokens";
import { CameraControls, type Framing } from "./CameraControls";
import { AXES, EciAxes } from "./EciAxes";
import { Earth, EarthPlaceholder } from "./Earth";
import { EphemerisPath } from "./EphemerisPath";
import { declutter } from "./geometry";
import { labelBox, placeLabel } from "./labels";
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
 *
 * Illustrative satellites move by two-body Kepler motion; real ones by their
 * SGP4 ephemerides (TEME, the frame the Earth turns in by GMST: teme.ts).
 */
export function Scene({ labels }: { labels: RefObject<Map<string, HTMLElement>> }) {
  const { clock, presets } = useSimulation();
  const { active, selectedSatelliteId, cameraMode, showAxes, select } = useView();
  const satellites = useMemo(() => activeSatellites(presets, active), [presets, active]);
  const reals = useRealSatelliteData();

  const world = useRef<Group>(null);
  /** The followed satellite the world's offset belongs to. */
  const heldFor = useRef<string | null>(null);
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
    const utcMs = epochMs + elapsedS * 1_000;

    if (earth.current) earth.current.rotation.y = earthRotationY(gmstRad(utcMs));

    for (const { def, preset } of satellites) {
      const orbit = preset.orbits.find((o) => o.id === def.orbitId)!;
      const state = stateAtTime(orbit.elements, def.meanAnomalyAtEpoch, elapsedS);
      liveStates.set(def.id, state);
      let p = positions.get(def.id);
      if (!p) positions.set(def.id, (p = new Vector3()));
      p.set(...eciToScene(state.position_m));
    }
    for (const { norad, data } of reals) {
      const id = realId(norad);
      const state = data ? stateAt(data.ephemeris, utcMs) : null;
      liveReal.set(norad, state && { utcMs, ...state });
      if (!state) {
        positions.delete(id); // outside its ephemeris: no marker, label or follow
        continue;
      }
      let p = positions.get(id);
      if (!p) positions.set(id, (p = new Vector3()));
      p.set(...temeKmToScene(state.r_km));
    }

    // Floating origin: keep the followed satellite at the origin. Followed but without a
    // position this instant (its ephemeris refetching after "Now"), the last offset holds,
    // so the camera does not land inside the Earth.
    const followed = followId ? positionOf(followId) : null;
    if (world.current) {
      if (followed) {
        world.current.position.copy(followed).negate();
        heldFor.current = followId;
      } else if (heldFor.current !== followId) {
        world.current.position.set(0, 0, 0);
        heldFor.current = null;
      }
    }
    const origin = world.current?.position ?? scratch.w.set(0, 0, 0);

    for (const [id, mesh] of markers.current) {
      const p = positions.get(id);
      mesh.visible = Boolean(p);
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

    // Labels in priority order (the selected satellite's first); one that would
    // overlap a label already shown is hidden.
    const order = [...labels.current.entries()];
    order.sort(([a], [b]) => Number(b === selectedSatelliteId) - Number(a === selectedSatelliteId));
    const boxes = order.map(([id, el]) => {
      const at = placeLabel(el, positions.get(id), origin, camera, size, scratch.v);
      return at && labelBox(el, at);
    });
    declutter(boxes).forEach((shown, k) => {
      if (!shown && boxes[k]) order[k]![1].style.visibility = "hidden";
    });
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
  const noradSelected = noradOf(selectedSatelliteId);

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
        {reals.map(
          ({ norad, data }) =>
            data && (
              <group key={realId(norad)}>
                <EphemerisPath
                  ephemeris={data.ephemeris}
                  periodS={data.periodS}
                  color={color.seriesNeutral}
                  opacity={norad === noradSelected ? 0.95 : 0.55}
                />
                <mesh ref={register(realId(norad))} onClick={onPick(realId(norad))} visible={false}>
                  <sphereGeometry args={[1, 16, 12]} />
                  <meshBasicMaterial color={color.seriesNeutral} />
                </mesh>
              </group>
            ),
        )}
        <mesh ref={ring} visible={false}>
          <ringGeometry args={[0.78, 1, 48]} />
          <meshBasicMaterial color={color.textPrimary} transparent opacity={0.9} depthTest={false} />
        </mesh>
      </group>
      <CameraControls
        framing={framingFor(cameraMode, followId)}
        frameKey={`${cameraMode}:${followId ?? ""}`}
        positionOf={positionOf}
      />
    </>
  );
}

function framingFor(mode: string, followId: string | null): Framing {
  if (mode === "follow" && followId) return { kind: "follow", id: followId };
  return { kind: "orbit", distance: mode === "geo" ? 150 : 26 };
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
