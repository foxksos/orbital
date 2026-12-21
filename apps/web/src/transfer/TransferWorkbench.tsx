"use client";

import { useEffect, useMemo, useState } from "react";
import { createClock, initialEpochMs, rateToPlay } from "@/sim/clock";
import { SimulationProvider, useSimulation } from "@/sim/context";
import { TimeControls } from "@/workbench/TimeControls";
import { ChartsPanel } from "./ChartsPanel";
import { ConfigurePanel } from "./ConfigurePanel";
import { fieldOf, useCompare, useDebounced, usePropellant, useSweep, ValidationProblem } from "./data";
import { ResultsPanel } from "./ResultsPanel";
import {
  compareRequest,
  parseScenario,
  propellantRequest,
  radiusM,
  type Scenario,
  scenarioToSearch,
  sweepRequest,
} from "./scenario";
import { animationWindowS, burnGroups, trajectoryView } from "./trajectory";
import { type TransferCamera } from "./TransferScene";
import { TransferViewport } from "./TransferViewport";
import styles from "./Transfer.module.css";

/** Transfers last from minutes to weeks: the slowest rates are not useful here. */
const TRANSFER_RATES = [60, 600, 3_600, 10_000, 100_000] as const;

/** Seconds of real time the animation of a transfer may take, at most. */
const PLAY_SECONDS = 60;

/** The mission design workbench (client only: URL, WebGL and the clock live there). */
export default function TransferWorkbench() {
  const [clock] = useState(() => createClock(initialEpochMs(window.location.search, Date.now())));
  return (
    <SimulationProvider clock={clock}>
      <Workbench />
    </SimulationProvider>
  );
}

function Workbench() {
  const { clock } = useSimulation();
  const [scenario, setScenario] = useState<Scenario>(() => parseScenario(window.location.search));
  const [camera, setCamera] = useState<TransferCamera>("fit");
  const settled = useDebounced(scenario, 350);

  // Keep the URL in step, so the scenario can be shared (no history entry per keystroke).
  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const epoch = params.get("epoch");
    const search = scenarioToSearch(settled) + (epoch ? `&epoch=${encodeURIComponent(epoch)}` : "");
    window.history.replaceState(null, "", `${window.location.pathname}${search}`);
  }, [settled]);

  const compareBody = useMemo(() => compareRequest({ ...settled, selected: "hohmann" }), [settled]);
  const sweepBody = useMemo(() => sweepRequest(settled), [settled]);
  const compare = useCompare(compareBody);
  const sweep = useSweep(sweepBody);

  const errors = useMemo(() => {
    const byField: Partial<Record<keyof Scenario, string>> = {};
    const problem = compare.error instanceof ValidationProblem ? compare.error : null;
    for (const d of problem?.details ?? []) {
      const field = fieldOf(d.loc);
      if (field && !byField[field]) byField[field] = d.msg;
    }
    const bi = compare.data?.outcomes.find((o) => o.key === "bi-elliptic");
    if (!problem && bi?.error && fieldOf(bi.error.loc)) byField.rbKm = bi.error.message;
    return byField;
  }, [compare.error, compare.data]);

  // Only a result for the scenario on screen drives the animation (not stale data).
  const stale = compare.isPlaceholderData || compare.isError;
  const { toAltitudeKm, toInclinationDeg, raanDeg } = settled;
  const { selected } = scenario;
  const { outcome, result, view, groups } = useMemo(() => {
    const found = stale ? undefined : compare.data?.outcomes.find((o) => o.key === selected);
    const plan = found?.result ?? null;
    return {
      outcome: found,
      result: plan,
      view: plan
        ? trajectoryView(plan, { radius_m: radiusM(toAltitudeKm), inclination_deg: toInclinationDeg }, raanDeg)
        : null,
      groups: plan ? burnGroups(plan) : [],
    };
  }, [compare.data, stale, selected, toAltitudeKm, toInclinationDeg, raanDeg]);

  // A new transfer restarts the clock over its own timeline.
  useEffect(() => {
    if (!view) return;
    const windowS = animationWindowS(view);
    clock.getState().setWindow(windowS, rateToPlay(windowS, PLAY_SECONDS, TRANSFER_RATES));
  }, [view, clock]);

  // The rocket equation for the selected strategy's burns and the spacecraft as typed.
  const propellant = usePropellant(
    result ? propellantRequest(settled, result.burns.map((b) => b.delta_v_ms)) : null,
  );
  const spacecraftErrors = useMemo(() => {
    const byField: Partial<Record<keyof Scenario, string>> = {};
    const problem = propellant.error instanceof ValidationProblem ? propellant.error : null;
    for (const d of problem?.details ?? []) {
      const field = fieldOf(d.loc);
      if (field && !byField[field]) byField[field] = d.msg;
    }
    return byField;
  }, [propellant.error]);

  // A failure the spacecraft fields do not explain (a server error, no API) is said in the
  // results, not left as a missing line.
  const propellantProblem =
    propellant.isError && Object.keys(spacecraftErrors).length === 0
      ? `The propellant could not be computed: ${propellant.error.message}`
      : null;

  const radii = [settled.fromAltitudeKm, settled.toAltitudeKm].map((a) => radiusM(a) / 1e6);
  if (scenario.selected === "bi-elliptic" && result?.intermediate_radius_m) radii.push(result.intermediate_radius_m / 1e6);
  const fitDistance = Math.min(Math.max(2.9 * Math.max(...radii), 26), 3_000);

  const apiProblem =
    compare.isError && !(compare.error instanceof ValidationProblem)
      ? "The ORBITAL API is unreachable, so nothing can be computed."
      : compare.error instanceof ValidationProblem && Object.keys(errors).length === 0
        ? compare.error.message
        : null;
  const data = compare.isError ? undefined : compare.data;

  return (
    <div className={styles.workbench}>
      <ConfigurePanel scenario={scenario} onChange={setScenario} errors={{ ...errors, ...spacecraftErrors }} />
      <div className={styles.stage}>
        <TransferViewport
          initialOrbit={data?.reference_orbits?.initial_orbit.positions_m ?? null}
          targetOrbit={data?.reference_orbits?.target_orbit.positions_m ?? null}
          transferArcs={outcome?.transfer_arcs?.map((arc) => arc.positions_m) ?? []}
          view={view}
          groups={groups}
          camera={camera}
          onCamera={setCamera}
          fitDistance={fitDistance}
          frameKey={`${scenario.selected}:${JSON.stringify(settled)}`}
        />
        <TimeControls rates={TRANSFER_RATES} />
      </div>
      <ChartsPanel
        compare={data}
        sweep={sweep.isError ? undefined : sweep.data}
        selected={scenario.selected}
        onSelect={(selected) => setScenario({ ...scenario, selected })}
        busy={compare.isFetching || sweep.isFetching}
      />
      <ResultsPanel
        data={data}
        selected={scenario.selected}
        onSelect={(selected) => setScenario({ ...scenario, selected })}
        error={apiProblem}
        // A placeholder is the previous request's answer: other burns, or another spacecraft.
        propellant={propellant.isError || propellant.isPlaceholderData ? undefined : propellant.data}
        propellantProblem={propellantProblem}
        massIs={settled.massIs}
      />
    </div>
  );
}
