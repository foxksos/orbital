"use client";

import { useEffect, useState } from "react";
import { BudgetBar, burnColor } from "@/charts/BudgetBar";
import { AssumptionsBadge } from "@/components/AssumptionsBadge";
import { R_EARTH_M } from "@/physics/constants";
import { formatDeltaV, formatElapsed, formatFlightTime, formatKm, formatSpeed } from "@/sim/format";
import { useClock } from "@/sim/context";
import type { CompareResponse, PropellantResponse, StrategyOutcome } from "./data";
import { spacecraftLive } from "./live";
import { type MassIs, STRATEGIES, type StrategyKey } from "./scenario";
import { deltaVSpentMs, type Phase } from "./trajectory";
import styles from "./Transfer.module.css";

const ROLE = {
  departure: "Departure",
  intermediate: "At r_b",
  arrival: "Arrival",
  plane_change: "Plane change",
} as const;

const SUBSCRIPT = "₀₁₂₃₄₅₆₇₈₉";
const sub = (n: number) => String(n).replace(/\d/g, (d) => SUBSCRIPT[Number(d)]!);

function strategyLabel(key: string): string {
  return STRATEGIES.find((s) => s.key === key)?.short ?? key;
}

function phaseText(phase: Phase | null, kind: string | undefined): string {
  if (!phase) return "…";
  if (phase.kind === "arrived") return "Arrived: on the target orbit";
  const what = kind === "bi_elliptic" ? (phase.index === 0 ? "outbound to r_b" : "inbound from r_b") : "transfer ellipse";
  return `Coast ${phase.index + 1} of ${phase.count}: ${what}`;
}

function Telemetry({ outcome }: { outcome: StrategyOutcome }) {
  const elapsed = useClock((s) => Math.floor(s.elapsedS));
  const [, setTick] = useState(0);
  useEffect(() => {
    const timer = window.setInterval(() => setTick((t) => t + 1), 200);
    return () => window.clearInterval(timer);
  }, []);
  const result = outcome.result!;
  const state = spacecraftLive.state;
  const next = result.burns.find((b) => b.time_s > elapsed + 1e-6);
  return (
    <section aria-label="Telemetry">
      <h2 className={styles.heading}>Telemetry</h2>
      <dl className={styles.readouts} data-testid="telemetry">
        <div><dt>Mission time</dt><dd>{formatElapsed(elapsed)}</dd></div>
        <div><dt>Phase</dt><dd data-testid="phase">{phaseText(spacecraftLive.phase, result.strategy)}</dd></div>
        <div><dt>Altitude</dt><dd>{state ? formatKm(state.radius_m - R_EARTH_M) : "…"}</dd></div>
        <div><dt>Speed</dt><dd>{state ? formatSpeed(state.speed_ms) : "…"}</dd></div>
        <div>
          <dt>Δv spent</dt>
          <dd>
            {formatDeltaV(deltaVSpentMs(result, elapsed))} of {formatDeltaV(result.delta_v_total_ms)}
          </dd>
        </div>
        <div>
          <dt>Next burn</dt>
          <dd>{next ? `in ${formatFlightTime(next.time_s - elapsed)}` : "none"}</dd>
        </div>
      </dl>
      <p className={styles.footnote}>Live values come from the animation; Δv and times from the API.</p>
    </section>
  );
}

const kgFormat = new Intl.NumberFormat("en-US", { maximumFractionDigits: 0 });

/** "1,861 kg" (whole kilograms). */
export function formatKg(kg: number): string {
  return `${kgFormat.format(kg)} kg`;
}

function PropellantSummary({ propellant, massIs }: { propellant: PropellantResponse; massIs: MassIs }) {
  const r = propellant.result;
  return (
    <>
      <p className={styles.propellant} data-testid="propellant-total">
        Propellant <strong>{formatKg(r.propellant_kg)}</strong> ({(100 * r.propellant_fraction).toFixed(0)}% of{" "}
        {formatKg(r.start_mass_kg)} at the start, {formatKg(r.final_mass_kg)}{" "}
        {massIs === "final" ? "delivered" : "after the last burn"}), at an exhaust velocity of{" "}
        {kgFormat.format(r.exhaust_velocity_ms)} m/s.
      </p>
      {propellant.model.notices.map((n) => (
        <p key={n.code} className={styles.notice} data-severity={n.severity}>
          {n.message}
        </p>
      ))}
    </>
  );
}

export function ResultsPanel({
  data,
  selected,
  onSelect,
  error,
  propellant,
  propellantProblem = null,
  massIs,
}: {
  data: CompareResponse | undefined;
  selected: StrategyKey;
  onSelect: (key: StrategyKey) => void;
  error: string | null;
  /** The rocket equation for the selected strategy's burns, once computed. */
  propellant?: PropellantResponse;
  /** Why there is no propellant, when the spacecraft fields do not say. */
  propellantProblem?: string | null;
  massIs: MassIs;
}) {
  const outcome = data?.outcomes.find((o) => o.key === selected);
  return (
    <aside className={styles.results} aria-label="Results">
      <section>
        <div className={styles.headingRow}>
          <h2 className={styles.heading}>Comparison</h2>
          {data && <AssumptionsBadge model={data.model} />}
        </div>
        {error && <p className={styles.problem} role="alert">{error}</p>}
        {data && (
          <table className={styles.comparison} data-testid="comparison">
            <thead>
              <tr><th>Strategy</th><th>Δv</th><th>Time</th></tr>
            </thead>
            <tbody>
              {data.outcomes.map((o) => {
                const key = o.key as StrategyKey;
                if (!o.result) {
                  return (
                    <tr key={key} className={styles.unavailable}>
                      <td colSpan={3}>
                        <span className={styles.strategyName}>{strategyLabel(key)}</span>
                        <span className={styles.reason}>Not applicable. {o.error?.message}</span>
                      </td>
                    </tr>
                  );
                }
                return (
                  <tr key={key} data-selected={key === selected || undefined}>
                    <td>
                      <label className={styles.choice}>
                        <input type="radio" name="strategy" checked={key === selected} onChange={() => onSelect(key)} />
                        <span className={styles.strategyName}>{strategyLabel(key)}</span>
                      </label>
                      {(data.lowest_delta_v_key === key || data.shortest_time_key === key) && (
                        <span className={styles.tags}>
                          {data.lowest_delta_v_key === key && <span className={styles.tag}>lowest Δv</span>}
                          {data.shortest_time_key === key && <span className={styles.tag}>fastest</span>}
                        </span>
                      )}
                    </td>
                    <td className={styles.num}>{formatDeltaV(o.result.delta_v_total_ms)}</td>
                    <td className={styles.num}>{formatFlightTime(o.result.time_of_flight_s)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </section>

      {outcome?.result && data && (
        <section aria-label="Selected strategy" data-testid="selected-strategy">
          <div className={styles.headingRow}>
            <h2 className={styles.strategyTitle}>{STRATEGIES.find((s) => s.key === selected)?.label}</h2>
            <AssumptionsBadge model={data.model} notices={outcome.notices} />
          </div>
          <p className={styles.figure}>
            <span data-testid="selected-total">{formatDeltaV(outcome.result.delta_v_total_ms)}</span>
            <span className={styles.figureSub}>in {formatFlightTime(outcome.result.time_of_flight_s)}</span>
          </p>
          <BudgetBar burns={outcome.result.burns.map((b, k) => ({ number: k + 1, deltaVMs: b.delta_v_ms }))} />
          <ol className={styles.burns}>
            {outcome.result.burns.map((b, k) => (
              <li key={k}>
                <span className={styles.swatch} style={{ background: burnColor(k + 1) }} aria-hidden="true" />
                <span className={styles.burnName}>
                  Δv{sub(k + 1)} {ROLE[b.role]}
                  {b.plane_change_deg > 0 && ` + ${b.plane_change_deg.toFixed(1)}° plane`}
                  <span className={styles.burnTime}>{formatElapsed(b.time_s)}</span>
                  {propellant?.result.burns[k] && (
                    <span className={styles.burnPropellant}>{formatKg(propellant.result.burns[k]!.propellant_kg)} of propellant</span>
                  )}
                </span>
                <span className={styles.num}>{formatDeltaV(b.delta_v_ms)}</span>
              </li>
            ))}
          </ol>
          {propellant && propellant.result.burns.length === outcome.result.burns.length && (
            <PropellantSummary propellant={propellant} massIs={massIs} />
          )}
          {propellantProblem && (
            <p className={styles.notice} data-severity="warning" role="alert">
              {propellantProblem}
            </p>
          )}
          {(outcome.notices ?? []).map((n) => (
            <p key={n.code} className={styles.notice} data-severity={n.severity}>
              {n.message}
            </p>
          ))}
        </section>
      )}

      {outcome?.result && <Telemetry outcome={outcome} />}
    </aside>
  );
}
