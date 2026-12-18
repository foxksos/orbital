"use client";

import dynamic from "next/dynamic";
import { useState } from "react";
import { createClock, initialEpochMs } from "@/sim/clock";
import { SimulationProvider } from "@/sim/context";
import { ScenarioPanel } from "./ScenarioPanel";
import { TimeControls } from "./TimeControls";
import styles from "./Workbench.module.css";

const Viewport = dynamic(() => import("@/viewer/Viewport"), {
  ssr: false,
  loading: () => <div className={styles.loading}>Loading the 3D view…</div>,
});

/** The mission workbench (client only: it reads the URL and the clock). */
export default function Workbench() {
  const [clock] = useState(() => createClock(initialEpochMs(window.location.search, Date.now())));
  return (
    <SimulationProvider clock={clock}>
      <div className={styles.workbench}>
        <ScenarioPanel />
        <div className={styles.stage}>
          <Viewport />
          <TimeControls />
        </div>
      </div>
    </SimulationProvider>
  );
}
