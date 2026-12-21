"use client";

import chartStyles from "@/charts/Charts.module.css";
import { LineChart } from "@/charts/LineChart";
import { enclosingTicks, formatUtcTick, padded, utcTicks } from "@/charts/scales";
import { formatWhen } from "@/data/format";
import { color } from "@/styles/tokens";
import { formatLatLon, type GroundPoint } from "./api";

/** The track's height above the WGS-84 ellipsoid against time: a time series. */
export function HeightChart({
  points,
  nowIso,
  objectName,
  figure,
  busy,
}: {
  points: GroundPoint[];
  nowIso: string;
  objectName: string;
  figure?: string;
  busy?: boolean;
}) {
  const xs = points.map((p) => Date.parse(p.time));
  const heights = points.map((p) => p.height_km);
  const xDomain: [number, number] = [xs[0]!, xs.at(-1)!];
  const [lo, hi] = padded([Math.min(...heights), Math.max(...heights)], 0.12);
  const yTicks = enclosingTicks(lo, hi, 4);
  const yDomain: [number, number] = [yTicks[0]!, yTicks.at(-1)!];
  const { ticks, stepMs } = utcTicks(xDomain[0], xDomain[1]);
  const low = heights.indexOf(Math.min(...heights));
  const high = heights.indexOf(Math.max(...heights));
  const now = Date.parse(nowIso);
  const everyN = Math.max(1, Math.round(points.length / 60)); // the table: about 60 rows

  return (
    <LineChart
      title="Height over time"
      caption={`${objectName} above the WGS-84 ellipsoid, by SGP4 (UTC)`}
      xs={xs}
      series={[{ key: "height", label: "height", color: color.series1, ys: heights }]}
      xDomain={xDomain}
      yDomain={yDomain}
      xTicks={ticks}
      yTicks={yTicks}
      formatX={(t) => formatUtcTick(t, stepMs)}
      formatY={(v) => v.toLocaleString("en-US")}
      xTitle="UTC"
      yTitle="height, km"
      references={now >= xDomain[0] && now <= xDomain[1] ? [{ axis: "x", value: now, label: "now" }] : []}
      marks={[
        { x: xs[low]!, y: heights[low]!, color: color.series1, label: `lowest ${heights[low]!.toFixed(1)} km` },
        { x: xs[high]!, y: heights[high]!, color: color.series1, label: `highest ${heights[high]!.toFixed(1)} km` },
      ]}
      readout={(k) => (
        <>
          <strong>{heights[k]!.toFixed(1)} km</strong>
          <span>{formatWhen(points[k]!.time)}</span>
          <span className={chartStyles.tooltipLabel}>
            over {formatLatLon(points[k]!.lat_deg, "lat")}, {formatLatLon(points[k]!.lon_deg, "lon")}
          </span>
        </>
      )}
      describe={`Height of ${objectName} over time, from ${heights[low]!.toFixed(1)} to ${heights[high]!.toFixed(1)} km`}
      table={
        <table className={chartStyles.table}>
          <thead>
            <tr>
              <th>Time (UTC)</th>
              <th>Height km</th>
            </tr>
          </thead>
          <tbody>
            {points
              .filter((_, i) => i % everyN === 0)
              .map((p) => (
                <tr key={p.time}>
                  <td>{formatWhen(p.time)}</td>
                  <td>{p.height_km.toFixed(1)}</td>
                </tr>
              ))}
          </tbody>
        </table>
      }
      figure={figure}
      busy={busy}
      testId="height-chart"
    />
  );
}
