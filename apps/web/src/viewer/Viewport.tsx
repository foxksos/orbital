"use client";

import { Canvas } from "@react-three/fiber";
import { useMemo, useRef } from "react";
import { useSimulation } from "@/sim/context";
import { type CameraMode, useView } from "@/sim/view";
import { AXES } from "./EciAxes";
import { activeSatellites, Scene } from "./Scene";
import styles from "./Viewport.module.css";

const CAMERA_MODES: { mode: CameraMode; label: string; title: string }[] = [
  { mode: "earth", label: "Earth", title: "Low and medium orbits" },
  { mode: "geo", label: "GEO", title: "Out to geostationary distance" },
  { mode: "follow", label: "Follow", title: "Close up on the selected satellite" },
];

/** The 3D viewport: canvas, labels over it, and camera controls. */
export default function Viewport() {
  const { presets } = useSimulation();
  const { active, selectedSatelliteId, cameraMode, showAxes, setCameraMode, setShowAxes } =
    useView();
  const labels = useRef(new Map<string, HTMLElement>());

  const labelItems = useMemo(() => {
    const items: { id: string; text: string; color: string; kind: "satellite" | "axis" }[] = [];
    const sats = activeSatellites(presets, active);
    for (const preset of presets.filter((p) => active.includes(p.id))) {
      const first = preset.satellites[0];
      if (first) items.push({ id: first.id, text: preset.name, color: preset.color, kind: "satellite" });
    }
    const selected = sats.find((s) => s.def.id === selectedSatelliteId);
    if (selected && !items.some((i) => i.id === selected.def.id)) {
      items.push({ id: selected.def.id, text: selected.def.name, color: selected.preset.color, kind: "satellite" });
    }
    if (showAxes) for (const axis of AXES) items.push({ id: axis.id, text: axis.text, color: "", kind: "axis" });
    return items;
  }, [presets, active, selectedSatelliteId, showAxes]);

  return (
    <div className={styles.viewport}>
      <div
        className={styles.canvas}
        role="img"
        aria-label="3D view of the Earth and the active orbits in an Earth-centered inertial frame"
      >
        <Canvas
          flat
          dpr={[1, 2]}
          camera={{ fov: 40, near: 0.005, far: 100_000 }}
          gl={{ logarithmicDepthBuffer: true, antialias: true }}
          data-testid="viewport-canvas"
        >
          <Scene labels={labels} />
        </Canvas>
      </div>
      <div className={styles.labels} aria-hidden="true">
        {labelItems.map((item) => (
          <div
            key={item.id}
            ref={(el) => {
              if (el) labels.current.set(item.id, el);
              else labels.current.delete(item.id);
            }}
            className={item.kind === "axis" ? styles.axisLabel : styles.label}
            style={{ visibility: "hidden" }}
          >
            {item.kind === "satellite" && (
              <span className={styles.swatch} style={{ background: item.color }} />
            )}
            {item.text}
          </div>
        ))}
      </div>
      <div className={styles.controls}>
        <div className={styles.segmented} role="group" aria-label="Camera">
          {CAMERA_MODES.map(({ mode, label, title }) => (
            <button
              key={mode}
              type="button"
              title={title}
              aria-pressed={cameraMode === mode}
              disabled={mode === "follow" && selectedSatelliteId === null}
              onClick={() => setCameraMode(mode)}
            >
              {label}
            </button>
          ))}
        </div>
        <button
          type="button"
          className={styles.toggle}
          aria-pressed={showAxes}
          onClick={() => setShowAxes(!showAxes)}
        >
          ECI axes
        </button>
      </div>
    </div>
  );
}
