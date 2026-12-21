"use client";

import chartStyles from "@/charts/Charts.module.css";
import { LineChart } from "@/charts/LineChart";
import { enclosingTicks, padded } from "@/charts/scales";
import { color } from "@/styles/tokens";
import type { DriftResponse } from "./api";
import { formatDegPerDay, formatSigned } from "./Drift";

/** J2's node and perigee rates against inclination at this orbit's size and shape, this orbit
 * marked: where it sits among its neighbours (sun-synchronous, critical inclination). */
export function DriftChart({ data, figure }: { data: DriftResponse; figure?: string }) {
  const curves = data.curves;
  const xs = curves.inclination_deg;
  const node = curves.raan_deg_per_day;
  const perigee = curves.arg_perigee_deg_per_day;
  const sun = data.sun.sun_deg_per_day;
  const i = data.mean_elements.inclination_deg;
  const all = [...node, ...perigee, 0, data.sun.sun_synchronous_inclination_deg !== null ? sun : 0];
  const [lo, hi] = padded([Math.min(...all), Math.max(...all)], 0.04);
  // The axis reaches the round ticks around the curves, so every gridline is labeled.
  const yTicks = enclosingTicks(lo, hi, 5);
  const yDomain: [number, number] = [yTicks[0]!, yTicks.at(-1)!];
  // High orbits turn by hundredths of a degree a day: as many decimals as the step needs.
  const decimals = Math.max(0, -Math.floor(Math.log10(yTicks[1]! - yTicks[0]!) + 1e-9));
  const table = (
    <table className={chartStyles.table}>
      <thead>
        <tr>
          <th>Inclination</th>
          <th>Node</th>
          <th>Perigee</th>
        </tr>
      </thead>
      <tbody>
        {xs.map((x, k) =>
          x % 5 === 0 ? (
            <tr key={x}>
              <td>{x}°</td>
              <td>{formatDegPerDay(node[k]!)}</td>
              <td>{formatDegPerDay(perigee[k]!)}</td>
            </tr>
          ) : null,
        )}
      </tbody>
    </table>
  );

  return (
    <LineChart
      title="J2's rates by inclination"
      caption={`At this orbit's mean size and shape (a = ${Math.round(data.mean_elements.semi_major_axis_km).toLocaleString("en-US")} km, e = ${data.mean_elements.eccentricity.toFixed(4)}), first order`}
      xs={xs}
      series={[
        { key: "node", label: "node", color: color.series1, ys: node },
        { key: "perigee", label: "perigee", color: color.series2, ys: perigee },
      ]}
      xDomain={[0, 180]}
      yDomain={yDomain}
      xTicks={[0, 30, 60, 90, 120, 150, 180]}
      yTicks={yTicks}
      formatX={(v) => `${v}°`}
      formatY={(v) => formatSigned(v, v === 0 ? 0 : decimals)}
      xTitle="inclination, °"
      yTitle="°/day"
      references={[
        ...(data.sun.sun_synchronous_inclination_deg !== null
          ? [{ axis: "y" as const, value: sun, label: `sun-synchronous, ${formatDegPerDay(sun)}` }]
          : []),
        { axis: "x" as const, value: i, label: `this orbit, ${i.toFixed(2)}°` },
      ]}
      marks={[
        { x: i, y: data.j2.raan_deg_per_day, color: color.series1 },
        { x: i, y: data.j2.arg_perigee_deg_per_day, color: color.series2 },
      ]}
      endLabels
      readout={(k) => (
        <>
          <strong>
            node {formatDegPerDay(node[k]!)}, perigee {formatDegPerDay(perigee[k]!)}
          </strong>
          <span className={chartStyles.tooltipLabel}>at {xs[k]}° inclination</span>
        </>
      )}
      describe={`J2's node and perigee rates against inclination; this orbit at ${i.toFixed(2)}°`}
      table={table}
      figure={figure}
      testId="drift-chart"
    />
  );
}
