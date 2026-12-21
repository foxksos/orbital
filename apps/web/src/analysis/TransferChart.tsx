"use client";

import { useRef, useState } from "react";
import { ChartFrame, Tooltip } from "@/charts/ChartFrame";
import styles from "@/charts/Charts.module.css";
import {
  axisFormatter,
  formatDuration,
  linearScale,
  logScale,
  logTicks,
  nearestIndex,
  niceLinearTicks,
} from "@/charts/scales";
import { useWidth } from "@/charts/useWidth";
import { formatWhen } from "@/data/format";
import { formatDeltaV } from "@/sim/format";
import { color } from "@/styles/tokens";
import type { LambertPoint } from "./api";

const HEIGHT = 220;
const M = { top: 16, right: 24, bottom: 32, left: 64 };

/** Consecutive points with the same safety, so unsafe stretches can be drawn apart. */
export function runsBySafety(points: LambertPoint[]): { safe: boolean; points: LambertPoint[] }[] {
  const runs: { safe: boolean; points: LambertPoint[] }[] = [];
  for (const p of points) {
    const last = runs.at(-1);
    if (last && last.safe === p.safe) last.points.push(p);
    else {
      // Share the boundary point so the line has no gap.
      runs.push({ safe: p.safe, points: last ? [last.points.at(-1)!, p] : [p] });
    }
  }
  return runs;
}

function arcText(p: LambertPoint): string {
  if (p.revolutions === 0) return "direct arc";
  return `${p.revolutions} whole turn${p.revolutions > 1 ? "s" : ""} first (${p.branch} path)`;
}

/** Total Δv against time of flight, the least marked; arcs into the atmosphere dashed. */
export function TransferChart({
  points,
  best,
  busy,
  figure,
}: {
  points: LambertPoint[];
  best: LambertPoint | null;
  busy?: boolean;
  figure?: string;
}) {
  const box = useRef<HTMLDivElement>(null);
  const width = useWidth(box);
  const [index, setIndex] = useState<number | null>(null);

  const tofs = points.map((p) => p.tof_s);
  const dvs = points.map((p) => p.delta_v_ms);
  const xDomain: [number, number] = [Math.min(...tofs), Math.max(...tofs)];
  const yDomain: [number, number] = [Math.min(...dvs) / 1.25, Math.max(...dvs) * 1.25];
  const hours = xDomain[1] > 3 * 3_600;
  const unit = hours ? 3_600 : 60;
  const xTicks = niceLinearTicks(xDomain[0] / unit, xDomain[1] / unit, 6)
    .map((t) => t * unit)
    .filter((t) => t >= xDomain[0] && t <= xDomain[1]);
  const yTicks = logTicks(yDomain[0], yDomain[1]);
  const x = linearScale(xDomain, [M.left, width - M.right]);
  const y = logScale(yDomain, [HEIGHT - M.bottom, M.top]);
  const yLabel = axisFormatter(yTicks);
  const path = (run: LambertPoint[]) =>
    run.map((p, k) => `${k ? "L" : "M"}${x(p.tof_s).toFixed(1)},${y(p.delta_v_ms).toFixed(1)}`).join("");
  const hovered = index === null ? null : points[index];

  const pick = (clientX: number, left: number) => {
    const tof = xDomain[0] + ((clientX - left - M.left) / (width - M.left - M.right)) * (xDomain[1] - xDomain[0]);
    setIndex(nearestIndex(tofs, tof));
  };

  const table = (
    <table className={styles.table}>
      <thead>
        <tr>
          <th>Flight time</th>
          <th>Arrival (UTC)</th>
          <th>Δv</th>
          <th>Leaving</th>
          <th>Arriving</th>
          <th>Turns</th>
          <th>Lowest point</th>
        </tr>
      </thead>
      <tbody>
        {points.map((p) => (
          <tr key={p.tof_s}>
            <td>{formatDuration(p.tof_s)}</td>
            <td>{formatWhen(p.arrival).slice(5, 16)}</td>
            <td>{formatDeltaV(p.delta_v_ms)}</td>
            <td>{formatDeltaV(p.delta_v1_ms)}</td>
            <td>{formatDeltaV(p.delta_v2_ms)}</td>
            <td>{p.revolutions}</td>
            <td>
              {Math.round(p.min_altitude_km).toLocaleString("en-US")} km{p.safe ? "" : " (atmosphere)"}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );

  return (
    <ChartFrame
      title="Δv against flight time"
      caption="Both burns, leaving now; log scale"
      table={table}
      busy={busy}
      figure={figure}
      testId="transfer-chart"
      legend={
        <>
          <span className={styles.legendItem}>
            <span className={styles.legendLine} style={{ borderColor: color.series1 }} aria-hidden="true" />
            Δv, both burns
          </span>
          <span className={styles.legendItem}>
            <span className={styles.legendDash} aria-hidden="true" />
            arc dips below 100 km: not flyable
          </span>
        </>
      }
    >
      <div ref={box} className={styles.plot}>
        <svg
          width={width}
          height={HEIGHT}
          role="img"
          tabIndex={0}
          aria-label="Δv against time of flight; use the arrow keys to read values"
          onMouseMove={(e) => pick(e.clientX, e.currentTarget.getBoundingClientRect().left)}
          onMouseLeave={() => setIndex(null)}
          onBlur={() => setIndex(null)}
          onKeyDown={(e) => {
            if (e.key === "ArrowRight") setIndex((i) => Math.min((i ?? -1) + 1, points.length - 1));
            if (e.key === "ArrowLeft") setIndex((i) => Math.max((i ?? points.length) - 1, 0));
          }}
        >
          {yTicks.map((t) => (
            <g key={t}>
              <line x1={M.left} x2={width - M.right} y1={y(t)} y2={y(t)} stroke={color.gridline} />
              <text x={M.left - 8} y={y(t)} className={styles.tick} textAnchor="end" dominantBaseline="middle">
                {yLabel(t)}
              </text>
            </g>
          ))}
          <line x1={M.left} x2={width - M.right} y1={HEIGHT - M.bottom} y2={HEIGHT - M.bottom} stroke={color.axis} />
          {xTicks.map((t) => (
            <text key={t} x={x(t)} y={HEIGHT - M.bottom + 16} className={styles.tick} textAnchor="middle">
              {formatDuration(t)}
            </text>
          ))}
          <text x={M.left} y={M.top - 6} className={styles.axisTitle}>
            Δv, m/s
          </text>
          <text x={width - M.right} y={HEIGHT - 2} className={styles.axisTitle} textAnchor="end">
            time of flight
          </text>
          {runsBySafety(points).map((run) => (
            <path
              key={`${run.safe}-${run.points[0]!.tof_s}`}
              d={path(run.points)}
              fill="none"
              stroke={run.safe ? color.series1 : color.textSecondary}
              strokeWidth={run.safe ? 2 : 1.5}
              strokeDasharray={run.safe ? undefined : "5 4"}
              strokeLinejoin="round"
              strokeLinecap="round"
            />
          ))}
          {hovered && (
            <line x1={x(hovered.tof_s)} x2={x(hovered.tof_s)} y1={M.top} y2={HEIGHT - M.bottom} stroke={color.textMuted} strokeWidth={1} />
          )}
          {best && (
            <g>
              <circle cx={x(best.tof_s)} cy={y(best.delta_v_ms)} r={5} fill={color.series1} stroke={color.panel} strokeWidth={2} />
              {/* Beside the point, on whichever side has room. */}
              <text
                x={x(best.tof_s) + (x(best.tof_s) > width - 90 ? -9 : 9)}
                y={y(best.delta_v_ms) + 16}
                textAnchor={x(best.tof_s) > width - 90 ? "end" : "start"}
                className={styles.pointLabelStrong}
              >
                least Δv
              </text>
            </g>
          )}
        </svg>
        {hovered && (
          <Tooltip x={x(hovered.tof_s)} y={y(hovered.delta_v_ms)} width={width}>
            <strong>{formatDeltaV(hovered.delta_v_ms)}</strong>
            <span>
              {formatDeltaV(hovered.delta_v1_ms)} + {formatDeltaV(hovered.delta_v2_ms)}
            </span>
            <span>
              {formatDuration(hovered.tof_s)}, {arcText(hovered)}
            </span>
            <span className={styles.tooltipLabel}>
              lowest {Math.round(hovered.min_altitude_km).toLocaleString("en-US")} km{hovered.safe ? "" : ": into the atmosphere"}
            </span>
          </Tooltip>
        )}
      </div>
    </ChartFrame>
  );
}

export { arcText };
