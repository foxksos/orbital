"use client";

import chartStyles from "@/charts/Charts.module.css";
import { LineChart } from "@/charts/LineChart";
import { formatUtcTick, utcTicks } from "@/charts/scales";
import { formatWhen } from "@/data/format";
import { color } from "@/styles/tokens";
import { formatAzimuth, formatSeconds, type PassesResponse } from "./api";

/** Each pass as a stem from the threshold to its highest elevation, at its culmination. */
export function PassesChart({ data, figure, busy }: { data: PassesResponse; figure?: string; busy?: boolean }) {
  const passes = data.passes;
  const start = Date.parse(data.start);
  const xDomain: [number, number] = [start, start + data.days * 86_400_000];
  const xs = passes.map((p) => Date.parse(p.culmination));
  const ys = passes.map((p) => p.max_elevation_deg);
  const { ticks, stepMs } = utcTicks(xDomain[0], xDomain[1]);
  const best = ys.length ? ys.indexOf(Math.max(...ys)) : -1;
  // A pass the window cuts (a geostationary satellite's is the whole window) is no brief one.
  const whole = passes.filter((p) => !p.rise && !p.set).length;
  const cut = passes.filter((p) => !p.rise !== !p.set).length;
  const cutText =
    whole && passes.length === 1 ? "; up for the whole window" : whole + cut ? `; ${whole + cut} cut by the window's start or end` : "";

  return (
    <LineChart
      title="Passes"
      caption={`The highest elevation of each pass, at its time (UTC); threshold ${data.min_elevation_deg}°${cutText}`}
      xs={xs}
      series={[{ key: "elevation", label: "highest elevation", color: color.series1, ys }]}
      mode="stems"
      stemFrom={data.min_elevation_deg}
      xDomain={xDomain}
      yDomain={[0, 90]}
      xTicks={ticks}
      yTicks={[0, 30, 60, 90]}
      formatX={(t) => formatUtcTick(t, stepMs)}
      formatY={(v) => `${v}°`}
      xTitle="UTC"
      yTitle="highest elevation"
      references={[{ axis: "y", value: data.min_elevation_deg, label: `threshold ${data.min_elevation_deg}°` }]}
      marks={best >= 0 ? [{ x: xs[best]!, y: ys[best]!, color: color.series1, label: `highest ${Math.round(ys[best]!)}°` }] : []}
      readout={(k) => {
        const p = passes[k]!;
        return (
          <>
            <strong>{p.max_elevation_deg.toFixed(1)}°</strong>
            <span>
              {formatWhen(p.culmination)} toward {formatAzimuth(p.culmination_azimuth_deg)}
            </span>
            <span className={chartStyles.tooltipLabel}>
              {p.rise ? `rises ${formatWhen(p.rise).slice(11)}` : "already up"}, {formatSeconds(p.duration_s)}
            </span>
          </>
        );
      }}
      describe={`${passes.length} passes above ${data.min_elevation_deg}° over ${data.days} days`}
      table={
        <table className={chartStyles.table}>
          <thead>
            <tr>
              <th>Highest at (UTC)</th>
              <th>Elevation</th>
              <th>Duration</th>
            </tr>
          </thead>
          <tbody>
            {passes.map((p) => (
              <tr key={p.culmination}>
                <td>{formatWhen(p.culmination)}</td>
                <td>{p.max_elevation_deg.toFixed(1)}°</td>
                <td>{formatSeconds(p.duration_s)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      }
      figure={figure}
      busy={busy}
      testId="passes-chart"
    />
  );
}
