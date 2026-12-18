"use client";

import { Canvas } from "@react-three/fiber";
import { useRef } from "react";
import { formatDeltaV } from "@/sim/format";
import { color } from "@/styles/tokens";
import styles from "@/viewer/Viewport.module.css";
import { type BurnGroup } from "./trajectory";
import { SPACECRAFT_ID, type TransferCamera, TransferScene, type TransferSceneProps } from "./TransferScene";
import own from "./TransferViewport.module.css";

const SUBSCRIPT = "₀₁₂₃₄₅₆₇₈₉";
const sub = (n: number) => String(n).replace(/\d/g, (d) => SUBSCRIPT[Number(d)]!);

function burnLabel(group: BurnGroup): string {
  return group.burns
    .map(({ number, burn }) => {
      const plane = burn.plane_change_deg > 0 ? ` (${burn.plane_change_deg.toFixed(1)}° plane)` : "";
      return `Δv${sub(number)} ${formatDeltaV(burn.delta_v_ms)}${plane}`;
    })
    .join(" + ");
}

const CAMERAS: { mode: TransferCamera; label: string; title: string }[] = [
  { mode: "fit", label: "Fit", title: "The whole transfer" },
  { mode: "earth", label: "Earth", title: "Close to the Earth" },
  { mode: "follow", label: "Follow", title: "Ride along with the spacecraft" },
];

export function TransferViewport({
  camera,
  onCamera,
  ...scene
}: Omit<TransferSceneProps, "labels"> & { onCamera: (mode: TransferCamera) => void }) {
  const labels = useRef(new Map<string, HTMLElement>());
  const items = [
    ...scene.groups.map((g, k) => ({ id: `burn:${k}`, text: burnLabel(g), burn: true })),
    ...(scene.view ? [{ id: SPACECRAFT_ID, text: "Spacecraft", burn: false }] : []),
  ];
  return (
    <div className={styles.viewport}>
      <div className={styles.canvas} role="img" aria-label="3D view of the transfer between the initial and target orbits">
        <Canvas flat dpr={[1, 2]} camera={{ fov: 40, near: 0.005, far: 100_000 }} gl={{ logarithmicDepthBuffer: true, antialias: true }}>
          <TransferScene {...scene} camera={camera} labels={labels} />
        </Canvas>
      </div>
      <div className={styles.labels} aria-hidden="true">
        {items.map((item) => (
          <div
            key={item.id}
            ref={(el) => {
              if (el) labels.current.set(item.id, el);
              else labels.current.delete(item.id);
            }}
            className={styles.label}
            style={{ visibility: "hidden" }}
          >
            {item.burn && <span className={own.diamond} aria-hidden="true" />}
            {item.text}
          </div>
        ))}
      </div>
      <div className={styles.controls}>
        <div className={styles.segmented} role="group" aria-label="Camera">
          {CAMERAS.map(({ mode, label, title }) => (
            <button
              key={mode}
              type="button"
              title={title}
              aria-pressed={camera === mode}
              disabled={mode === "follow" && !scene.view}
              onClick={() => onCamera(mode)}
            >
              {label}
            </button>
          ))}
        </div>
      </div>
      <ul className={own.legend} aria-label="Legend">
        <li><span className={own.line} style={{ background: color.orbitInitial }} />Initial orbit</li>
        <li><span className={own.line} style={{ background: color.orbitTarget }} />Target orbit</li>
        <li><span className={own.line} style={{ background: color.orbitTransfer }} />Transfer</li>
        <li><span className={own.diamond} />Burn and Δv direction</li>
        <li><span className={own.dot} />Spacecraft</li>
      </ul>
    </div>
  );
}
