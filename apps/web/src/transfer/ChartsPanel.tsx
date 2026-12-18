"use client";

import { useState } from "react";
import { SweepChart } from "@/charts/SweepChart";
import { TradeChart } from "@/charts/TradeChart";
import type { CompareResponse, SweepResponse } from "./data";
import { STRATEGIES, type StrategyKey } from "./scenario";
import styles from "./Transfer.module.css";

const BASELINE_LABEL = "two-burn";

export function ChartsPanel({
  compare,
  sweep,
  selected,
  onSelect,
  busy,
}: {
  compare: CompareResponse | undefined;
  sweep: SweepResponse | undefined;
  selected: StrategyKey;
  onSelect: (key: StrategyKey) => void;
  busy: boolean;
}) {
  const points = (compare?.outcomes ?? [])
    .filter((o) => o.result)
    .map((o) => ({
      key: o.key,
      label: STRATEGIES.find((s) => s.key === o.key)?.short ?? o.key,
      deltaVMs: o.result!.delta_v_total_ms,
      timeOfFlightS: o.result!.time_of_flight_s,
    }));
  const family = (sweep?.points ?? []).map((p) => ({
    rbM: p.intermediate_radius_m,
    deltaVMs: p.delta_v_total_ms,
    timeOfFlightS: p.time_of_flight_s,
  }));
  const baseline = sweep ? { deltaVMs: sweep.baseline.delta_v_total_ms, label: BASELINE_LABEL } : null;
  const bi = compare?.outcomes.find((o) => o.key === "bi-elliptic")?.result;
  const [tab, setTab] = useState<"trade" | "sweep">("trade");
  return (
    <section className={styles.charts} aria-label="Trade-offs">
      <div className={styles.chartTabs} role="tablist" aria-label="Charts">
        <button type="button" role="tab" aria-selected={tab === "trade"} onClick={() => setTab("trade")}>
          Δv vs flight time
        </button>
        <button type="button" role="tab" aria-selected={tab === "sweep"} onClick={() => setTab("sweep")}>
          Bi-elliptic Δv vs r_b
        </button>
      </div>
      {tab === "trade" ? (
      <TradeChart
        points={points}
        selectedKey={selected}
        family={family}
        baseline={baseline}
        onSelect={(key) => onSelect(key as StrategyKey)}
        busy={busy}
      />
      ) : (
      <SweepChart
        points={family}
        baseline={baseline}
        chosen={
          bi?.intermediate_radius_m
            ? { rbM: bi.intermediate_radius_m, deltaVMs: bi.delta_v_total_ms, selected: selected === "bi-elliptic" }
            : null
        }
        busy={busy}
      />
      )}
    </section>
  );
}
