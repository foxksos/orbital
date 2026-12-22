"use client";

import { useRef, useState } from "react";
import { formatDeltaV } from "@/sim/format";
import { color } from "@/styles/tokens";
import { ChartFrame, Tooltip } from "./ChartFrame";
import styles from "./Charts.module.css";
import {
  axisFormatter,
  formatDuration,
  linearScale,
  logScale,
  niceLinearTicks,
  padded,
  timeTicks,
} from "./scales";
import { useWidth } from "./useWidth";

export interface TradePoint {
  key: string;
  label: string;
  deltaVMs: number;
  timeOfFlightS: number;
}

const HEIGHT = 210;
const M = { top: 14, right: 150, bottom: 30, left: 52 };
/** Flight times below this plot at this value (a pure plane change takes no time). */
const MIN_TIME_S = 60;

/** Δv against flight time: each strategy, and the bi-elliptic family across r_b. */
export function TradeChart({
  points,
  selectedKey,
  family,
  baseline,
  onSelect,
  busy,
}: {
  points: TradePoint[];
  selectedKey: string;
  family: { deltaVMs: number; timeOfFlightS: number; rbM: number }[];
  baseline: { deltaVMs: number; label: string } | null;
  onSelect: (key: string) => void;
  busy?: boolean;
}) {
  const box = useRef<HTMLDivElement>(null);
  const width = useWidth(box);
  const [hover, setHover] = useState<string | null>(null);

  const times = [...points, ...family].map((p) => Math.max(p.timeOfFlightS, MIN_TIME_S));
  const dvs = [...points, ...family].map((p) => p.deltaVMs).concat(baseline ? [baseline.deltaVMs] : []);
  const has = times.length > 0;
  const xDomain: [number, number] = has ? [Math.min(...times) / 1.6, Math.max(...times) * 1.6] : [60, 6e6];
  const [ylo, yhi] = has ? padded([Math.min(...dvs), Math.max(...dvs)]) : [0, 1];
  const yTicks = niceLinearTicks(ylo, yhi, 4);
  const yDomain: [number, number] = [Math.min(ylo, yTicks[0] ?? ylo), Math.max(yhi, yTicks.at(-1) ?? yhi)];
  const x = logScale(xDomain, [M.left, width - M.right]);
  const y = linearScale(yDomain, [HEIGHT - M.bottom, M.top]);
  const xTicks = timeTicks(xDomain[0], xDomain[1]);
  const yLabel = axisFormatter(yTicks);
  const familyPath = family
    .map((p, k) => `${k ? "L" : "M"}${x(Math.max(p.timeOfFlightS, MIN_TIME_S)).toFixed(1)},${y(p.deltaVMs).toFixed(1)}`)
    .join("");
  const hovered = points.find((p) => p.key === hover);
  const lastFamily = family.at(-1);

  const table = (
    <table className={styles.table}>
      <thead>
        <tr><th>Strategy</th><th>Δv</th><th>Flight time</th></tr>
      </thead>
      <tbody>
        {points.map((p) => (
          <tr key={p.key}>
            <td>{p.label}</td>
            <td>{formatDeltaV(p.deltaVMs)}</td>
            <td>{formatDuration(p.timeOfFlightS)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );

  return (
    <ChartFrame
      title="Δv against flight time"
      caption="Time on a log scale"
      table={table}
      busy={busy}
    >
      <div ref={box} className={styles.plot}>
        <svg width={width} height={HEIGHT} role="group" aria-label="Δv against flight time for each strategy">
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
          <text x={M.left} y={M.top - 4} className={styles.axisTitle}>Δv, m/s</text>

          {baseline && (
            <g>
              <line
                x1={M.left}
                x2={width - M.right}
                y1={y(baseline.deltaVMs)}
                y2={y(baseline.deltaVMs)}
                stroke={color.textSecondary}
                strokeWidth={1.5}
                strokeDasharray="6 4"
              />
              <text x={width - M.right + 6} y={y(baseline.deltaVMs)} className={styles.refLabel} dominantBaseline="middle">
                {baseline.label} {formatDeltaV(baseline.deltaVMs)}
              </text>
            </g>
          )}
          {family.length > 1 && (
            <g>
              <path d={familyPath} fill="none" stroke={color.textMuted} strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />
              {lastFamily && (
                <text
                  x={x(Math.max(lastFamily.timeOfFlightS, MIN_TIME_S)) + 6}
                  y={y(lastFamily.deltaVMs)}
                  className={styles.refLabel}
                  dominantBaseline="middle"
                >
                  bi-elliptic, r_b to SOI edge
                </text>
              )}
            </g>
          )}
          {points.map((p) => {
            const cx = x(Math.max(p.timeOfFlightS, MIN_TIME_S));
            const cy = y(p.deltaVMs);
            const selected = p.key === selectedKey;
            return (
              <g
                key={p.key}
                className={styles.point}
                tabIndex={0}
                role="button"
                aria-label={`${p.label}: ${formatDeltaV(p.deltaVMs)}, ${formatDuration(p.timeOfFlightS)}`}
                aria-pressed={selected}
                onMouseEnter={() => setHover(p.key)}
                onMouseLeave={() => setHover(null)}
                onFocus={() => setHover(p.key)}
                onBlur={() => setHover(null)}
                onClick={() => onSelect(p.key)}
                onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && onSelect(p.key)}
              >
                <circle cx={cx} cy={cy} r={12} fill="transparent" />
                <circle
                  cx={cx}
                  cy={cy}
                  r={selected ? 5 : 4}
                  fill={selected ? color.series1 : color.seriesNeutral}
                  stroke={color.panel}
                  strokeWidth={2}
                />
                <text x={cx + 9} y={cy - 8} className={selected ? styles.pointLabelStrong : styles.pointLabel}>
                  {p.label}
                </text>
              </g>
            );
          })}
        </svg>
        {hovered && (
          <Tooltip
            x={x(Math.max(hovered.timeOfFlightS, MIN_TIME_S))}
            y={y(hovered.deltaVMs)}
            width={width}
          >
            <strong>{formatDeltaV(hovered.deltaVMs)}</strong>
            <span>{formatDuration(hovered.timeOfFlightS)}</span>
            <span className={styles.tooltipLabel}>{hovered.label}</span>
          </Tooltip>
        )}
      </div>
    </ChartFrame>
  );
}
