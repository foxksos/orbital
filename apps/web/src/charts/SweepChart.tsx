"use client";

import { useRef, useState } from "react";
import { formatDeltaV, formatKm } from "@/sim/format";
import { color } from "@/styles/tokens";
import { ChartFrame, Tooltip } from "./ChartFrame";
import styles from "./Charts.module.css";
import {
  axisFormatter,
  formatDuration,
  linearScale,
  logScale,
  logTicks,
  nearestIndex,
  niceLinearTicks,
  padded,
} from "./scales";
import { useWidth } from "./useWidth";

export interface SweepPoint {
  rbM: number;
  deltaVMs: number;
  timeOfFlightS: number;
}

const HEIGHT = 210;
const M = { top: 14, right: 150, bottom: 30, left: 52 };
/** Beyond this radius the Sun's and Moon's gravity matter (docs/SCIENCE.md §3). */
const PERTURBATION_RADIUS_M = 200_000e3;

/** Bi-elliptic Δv as r_b grows, against the best two-burn transfer. */
export function SweepChart({
  points,
  baseline,
  chosen,
  busy,
}: {
  points: SweepPoint[];
  baseline: { deltaVMs: number; label: string } | null;
  chosen: { rbM: number; deltaVMs: number; selected: boolean } | null;
  busy?: boolean;
}) {
  const box = useRef<HTMLDivElement>(null);
  const width = useWidth(box);
  const [index, setIndex] = useState<number | null>(null);

  const has = points.length > 1;
  const xDomain: [number, number] = has ? [points[0]!.rbM / 1e3, points.at(-1)!.rbM / 1e3] : [1e4, 1e6];
  const dvs = points.map((p) => p.deltaVMs).concat(baseline ? [baseline.deltaVMs] : []);
  const [ylo, yhi] = has ? padded([Math.min(...dvs), Math.max(...dvs)]) : [0, 1];
  const yTicks = niceLinearTicks(ylo, yhi, 4);
  const yDomain: [number, number] = [Math.min(ylo, yTicks[0] ?? ylo), Math.max(yhi, yTicks.at(-1) ?? yhi)];
  const x = logScale(xDomain, [M.left, width - M.right]);
  const y = linearScale(yDomain, [HEIGHT - M.bottom, M.top]);
  const xTicks = logTicks(xDomain[0], xDomain[1]);
  const xLabel = axisFormatter(xTicks);
  const yLabel = axisFormatter(yTicks);
  const path = points.map((p, k) => `${k ? "L" : "M"}${x(p.rbM / 1e3).toFixed(1)},${y(p.deltaVMs).toFixed(1)}`).join("");
  const bandStart = Math.max(PERTURBATION_RADIUS_M / 1e3, xDomain[0]);
  const hovered = index === null ? null : points[index];

  const pick = (clientX: number, left: number) => {
    const rbKm = 10 ** (Math.log10(xDomain[0]) + ((clientX - left - M.left) / (width - M.left - M.right)) * Math.log10(xDomain[1] / xDomain[0]));
    setIndex(nearestIndex(points.map((p) => p.rbM / 1e3), rbKm));
  };

  const table = (
    <table className={styles.table}>
      <thead>
        <tr><th>r_b</th><th>Δv</th><th>Flight time</th></tr>
      </thead>
      <tbody>
        {points.map((p) => (
          <tr key={p.rbM}>
            <td>{formatKm(p.rbM)}</td>
            <td>{formatDeltaV(p.deltaVMs)}</td>
            <td>{formatDuration(p.timeOfFlightS)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );

  return (
    <ChartFrame
      title="Bi-elliptic Δv against r_b"
      caption="r_b from the larger orbit to the edge of Earth's sphere of influence, log scale"
      table={table}
      busy={busy}
      legend={
        <>
          <span className={styles.legendItem}>
            <span className={styles.legendLine} aria-hidden="true" />
            bi-elliptic Δv
          </span>
          <span className={styles.legendItem}>
            <span className={styles.legendDash} aria-hidden="true" />
            best two-burn transfer
          </span>
          <span className={styles.legendItem}>
            <span className={styles.legendBand} aria-hidden="true" />
            beyond 200,000 km: Sun and Moon significant, not modeled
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
          aria-label="Bi-elliptic Δv against intermediate radius r_b; use the arrow keys to read values"
          onMouseMove={(e) => has && pick(e.clientX, e.currentTarget.getBoundingClientRect().left)}
          onMouseLeave={() => setIndex(null)}
          onBlur={() => setIndex(null)}
          onKeyDown={(e) => {
            if (!has) return;
            if (e.key === "ArrowRight") setIndex((i) => Math.min((i ?? -1) + 1, points.length - 1));
            if (e.key === "ArrowLeft") setIndex((i) => Math.max((i ?? points.length) - 1, 0));
          }}
        >
          {has && bandStart < xDomain[1] && (
            <g>
              <rect
                x={x(bandStart)}
                y={M.top}
                width={width - M.right - x(bandStart)}
                height={HEIGHT - M.top - M.bottom}
                fill={color.seriesNeutral}
                opacity={0.08}
              />
            </g>
          )}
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
              {xLabel(t)}
            </text>
          ))}
          <text x={M.left} y={M.top - 4} className={styles.axisTitle}>Δv, m/s</text>
          <text x={width - M.right} y={HEIGHT - 2} className={styles.axisTitle} textAnchor="end">r_b, km</text>

          {baseline && (
            <g>
              <line x1={M.left} x2={width - M.right} y1={y(baseline.deltaVMs)} y2={y(baseline.deltaVMs)} stroke={color.textSecondary} strokeWidth={1.5} strokeDasharray="6 4" />
              <text x={width - M.right + 6} y={y(baseline.deltaVMs)} className={styles.refLabel} dominantBaseline="middle">
                {baseline.label} {formatDeltaV(baseline.deltaVMs)}
              </text>
            </g>
          )}
          {has && <path d={path} fill="none" stroke={color.textMuted} strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />}
          {hovered && (
            <line x1={x(hovered.rbM / 1e3)} x2={x(hovered.rbM / 1e3)} y1={M.top} y2={HEIGHT - M.bottom} stroke={color.textMuted} strokeWidth={1} />
          )}
          {chosen && chosen.rbM / 1e3 >= xDomain[0] && chosen.rbM / 1e3 <= xDomain[1] && (
            <g>
              <circle
                cx={x(chosen.rbM / 1e3)}
                cy={y(chosen.deltaVMs)}
                r={chosen.selected ? 5 : 4}
                fill={chosen.selected ? color.series1 : color.seriesNeutral}
                stroke={color.panel}
                strokeWidth={2}
              />
              <text x={x(chosen.rbM / 1e3) + 9} y={y(chosen.deltaVMs) - 8} className={styles.pointLabel}>
                your r_b
              </text>
            </g>
          )}
        </svg>
        {hovered && (
          <Tooltip x={x(hovered.rbM / 1e3)} y={y(hovered.deltaVMs)} width={width}>
            <strong>{formatDeltaV(hovered.deltaVMs)}</strong>
            <span>{formatDuration(hovered.timeOfFlightS)}</span>
            <span className={styles.tooltipLabel}>r_b {formatKm(hovered.rbM)}</span>
          </Tooltip>
        )}
      </div>
    </ChartFrame>
  );
}
