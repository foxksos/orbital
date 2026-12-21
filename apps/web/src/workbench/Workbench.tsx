"use client";

import dynamic from "next/dynamic";
import { useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";
import { type ClockStore, createClock, initialEpochMs } from "@/sim/clock";
import { SimulationProvider } from "@/sim/context";
import { followSatsInUrl, noradOf, parseSats, realId, useRealSatellites, withSats } from "@/sim/real";
import { useView } from "@/sim/view";
import { ScenarioPanel } from "./ScenarioPanel";
import { TimeControls } from "./TimeControls";
import styles from "./Workbench.module.css";

const Viewport = dynamic(() => import("@/viewer/Viewport"), {
  ssr: false,
  loading: () => <div className={styles.loading}>Loading the 3D view…</div>,
});

/**
 * The URL decides the start: ``?epoch=`` the clock, ``?sats=`` the real
 * satellites (shown alone, the first one selected; presets can be switched
 * back on).
 */
function startFrom(search: string): ClockStore {
  const sats = parseSats(search);
  useRealSatellites.getState().replace(sats);
  const view = useView.getState();
  if (sats.length) useView.setState({ active: [], selectedSatelliteId: realId(sats[0]!), cameraMode: "earth" });
  else if (noradOf(view.selectedSatelliteId) !== null) view.select(null);
  return createClock(initialEpochMs(search, Date.now()));
}

/** The mission workbench (client only: it reads the URL and the clock). */
export default function Workbench() {
  // The params of the URL being shown, also on a client-side navigation
  // (window.location can still hold the previous URL while this renders).
  const params = useSearchParams();
  const search = params.toString();
  const [clock] = useState(() => startFrom(`?${search}`));
  // A later navigation to this page with other ?sats= (the header's link, say) re-renders
  // the workbench without remounting it: follow the URL there too.
  useEffect(() => followSatsInUrl(`?${search}`), [search]);
  // Keep ?sats= in step with the shown satellites, so a view can be reloaded or shared.
  useEffect(
    () =>
      useRealSatellites.subscribe((state, previous) => {
        if (state.norads === previous.norads) return;
        const { pathname, search, hash } = window.location;
        window.history.replaceState(null, "", `${pathname}${withSats(search, state.norads)}${hash}`);
      }),
    [],
  );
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
