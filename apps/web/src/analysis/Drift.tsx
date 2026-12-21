"use client";

import dataStyles from "@/data/Data.module.css";
import { formatNumber } from "@/data/format";
import { type DriftResponse, driftFigure, useDrift } from "./api";
import styles from "./Analysis.module.css";
import { DriftChart } from "./DriftChart";

/** A number to ``decimals`` places with a true minus sign, and none on a zero ("−0.0" → "0.0"). */
export function formatSigned(value: number, decimals: number): string {
  const text = value.toFixed(decimals);
  return Number(text) === 0 ? (0).toFixed(decimals) : text.replace("-", "−");
}

/** "−4.957 °/day", "0.0188 °/day": three decimals past one degree, else four. */
export function formatDegPerDay(value: number): string {
  return `${formatSigned(value, Math.abs(value) >= 1 ? 3 : 4)} °/day`;
}

/** 22.5 → "22:30" (hours of a day). */
export function formatClock(hours: number): string {
  const minutes = Math.round((((hours % 24) + 24) % 24) * 60) % 1_440;
  return `${String(Math.floor(minutes / 60)).padStart(2, "0")}:${String(minutes % 60).padStart(2, "0")}`;
}

function sunText(d: DriftResponse): string {
  const sun = d.sun;
  const drift = sun.mltan_drift_min_per_day;
  if (sun.sun_synchronous) {
    return `Sun-synchronous: the node turns with the mean Sun (${formatDegPerDay(sun.sun_deg_per_day)}), so it keeps its local time.`;
  }
  const allHours = Math.abs(drift) > 0 ? 1_440 / Math.abs(drift) : null;
  return (
    `Not sun-synchronous: the node's local time moves ${Math.abs(drift).toFixed(1)} min a day ${drift < 0 ? "earlier" : "later"}` +
    (allHours !== null && allHours < 3_650 ? `, through every hour in ${formatNumber(allHours)} days.` : ".")
  );
}

/** How the orbit's plane and perigee turn under J2, and where its node is from the Sun. */
export function Drift({ norad }: { norad: number }) {
  const drift = useDrift(norad, true);
  if (drift.isError) return <p role="alert">{drift.error.message}</p>;
  const d = drift.data;
  if (!d) return <p className={styles.note}>Computing the drift…</p>;
  const sso = d.sun.sun_synchronous_inclination_deg;
  const eccentric = d.mean_elements.eccentricity >= 0.001;

  return (
    <section aria-labelledby="drift-heading" data-testid="drift">
      <h2 className={dataStyles.heading} id="drift-heading">
        How the orbit turns (J2)
      </h2>
      <p className={styles.note}>
        Earth&apos;s equatorial bulge turns the orbit&apos;s plane and its ellipse slowly and steadily: the
        ascending node moves west for a prograde orbit and east for a retrograde one, and the perigee rotates
        within the plane. ORBITAL&apos;s first-order closed form beside SGP4&apos;s own rates, which add J2 squared
        and J4 terms.
      </p>
      <div className={styles.tableWrap}>
        <table className={styles.table} data-testid="drift-rates">
          <thead>
            <tr>
              <th>Rate of the mean</th>
              <th>J2, first order</th>
              <th>SGP4</th>
              <th>A full turn</th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <td>Ascending node (RAAN {d.mean_elements.raan_deg.toFixed(2)}°)</td>
              <td>{formatDegPerDay(d.j2.raan_deg_per_day)}</td>
              <td>{formatDegPerDay(d.sgp4.raan_deg_per_day)}</td>
              <td>{d.j2.nodal_cycle_days !== null ? `${formatNumber(d.j2.nodal_cycle_days, 1)} days` : "stands still"}</td>
            </tr>
            <tr>
              <td>
                Perigee (argument {d.mean_elements.arg_perigee_deg.toFixed(2)}°{eccentric ? "" : ", hardly defined"})
              </td>
              <td>{formatDegPerDay(d.j2.arg_perigee_deg_per_day)}</td>
              <td>{formatDegPerDay(d.sgp4.arg_perigee_deg_per_day)}</td>
              <td>{d.j2.apsidal_cycle_days !== null ? `${formatNumber(d.j2.apsidal_cycle_days, 1)} days` : "stands still"}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <dl className={`${styles.facts} ${styles.spaced}`} data-testid="drift-sun">
        <div>
          <dt>Node&apos;s mean local time</dt>
          <dd>
            ↑ {formatClock(d.sun.mltan_hours)} · ↓ {formatClock(d.sun.mltan_hours + 12)}
          </dd>
        </div>
        <div>
          <dt>Its drift</dt>
          <dd>{formatSigned(d.sun.mltan_drift_min_per_day, 1)} min/day</dd>
        </div>
        <div>
          <dt>Sun-synchronous at</dt>
          <dd>{sso !== null ? `i = ${sso.toFixed(2)}°` : "none (too high)"}</dd>
        </div>
        <div>
          <dt>This orbit</dt>
          <dd>i = {d.mean_elements.inclination_deg.toFixed(2)}°</dd>
        </div>
      </dl>
      <p className={styles.note}>
        {sunText(d)} Local times are mean solar time at the element set&apos;s epoch: ascending ↑, descending ↓.
        {eccentric &&
          ` The perigee stands still at the critical inclination, ${d.critical_inclination_deg.toFixed(2)}° (Molniya and Tundra orbits use it).`}
      </p>
      <DriftChart data={d} figure={driftFigure(norad)} />
      <ul className={styles.note}>
        {d.notes.map((note) => (
          <li key={note}>{note}</li>
        ))}
      </ul>
    </section>
  );
}
