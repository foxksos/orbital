"use client";

import { type ReactNode, useRef, useState } from "react";
import { color } from "@/styles/tokens";
import { ChartFrame, Tooltip } from "./ChartFrame";
import styles from "./Charts.module.css";
import { axisFormatter, linearScale, logScale, niceLinearTicks } from "./scales";
import { useWidth } from "./useWidth";

const HEIGHT = 200;
const M = { top: 16, right: 16, bottom: 32, left: 56 };
/** Between bars, so the surface shows through. */
const GAP = 2;
const RADIUS = 4;
const whole = new Intl.NumberFormat("en-US");

/** A bar from the baseline y0 up to y1, its top corners rounded. */
export function barPath(x: number, w: number, y0: number, y1: number, r = RADIUS): string {
  const k = Math.max(0, Math.min(r, w / 2, y0 - y1));
  return `M${x},${y0}V${y1 + k}Q${x},${y1} ${x + k},${y1}H${x + w - k}Q${x + w},${y1} ${x + w},${y1 + k}V${y0}Z`;
}

/** Powers of ten from 1 through ``max`` (a log count axis). */
export function powersOfTen(max: number): number[] {
  const out: number[] = [];
  for (let v = 1; v <= max * (1 + 1e-9); v *= 10) out.push(v);
  return out;
}

/** Index of the bin holding ``px`` (bin k spans xs[k] to xs[k + 1]), or null. */
export function binAt(xs: readonly number[], px: number): number | null {
  for (let k = 0; k < xs.length - 1; k++) if (px >= xs[k]! && px < xs[k + 1]!) return k;
  return null;
}

export interface HistogramChartProps {
  title: string;
  caption: string;
  /** Bin edges; bin k is [edges[k], edges[k + 1]). */
  edges: readonly number[];
  counts: readonly number[];
  xScale: "linear" | "log";
  yScale?: "linear" | "log";
  xTicks: readonly number[];
  formatTick: (value: number) => string;
  xTitle: string;
  /** A bin for people: "450–475 km". */
  formatBin: (low: number, high: number) => string;
  /** Every object counted, the bins and what falls outside them. */
  total: number;
  /** Counted apart, for the table: [label, count]. */
  outside?: [string, number][];
  actions?: ReactNode;
  /** The chart's figure endpoint and query (docs/adr/0012). */
  figure?: string;
  busy?: boolean;
  testId?: string;
}

/** Counts in bins: one series, hover or arrow keys to read a bin, a table view. */
export function HistogramChart({
  title,
  caption,
  edges,
  counts,
  xScale,
  yScale = "linear",
  xTicks,
  formatTick,
  xTitle,
  formatBin,
  total,
  outside = [],
  actions,
  figure,
  busy,
  testId,
}: HistogramChartProps) {
  const box = useRef<HTMLDivElement>(null);
  const width = useWidth(box);
  const [index, setIndex] = useState<number | null>(null);

  const domain: [number, number] = [edges[0]!, edges[edges.length - 1]!];
  const range: [number, number] = [M.left, width - M.right];
  const x = xScale === "log" ? logScale(domain, range) : linearScale(domain, range);
  const max = Math.max(1, ...counts);
  const yTicks = yScale === "log" ? powersOfTen(max) : niceLinearTicks(0, max, 4).filter(Number.isInteger);
  const top = yScale === "log" ? max * 1.6 : Math.max(max, yTicks.at(-1) ?? max);
  // A log axis starts below one, so a bin of one object still shows.
  const floor = yScale === "log" ? 0.5 : 0;
  const y = (yScale === "log" ? logScale : linearScale)([floor, top], [HEIGHT - M.bottom, M.top]);
  const yLabel = axisFormatter(yTicks);
  const xs = edges.map(x);
  const hovered = index;
  const share = (n: number) => {
    const pct = total ? (100 * n) / total : NaN;
    // Shares under 0.1% keep a second decimal, so they do not read as none.
    return Number.isFinite(pct) ? `${pct.toFixed(pct > 0 && pct < 0.1 ? 2 : 1)}%` : "–";
  };

  const table = (
    <table className={styles.table}>
      <thead>
        <tr>
          <th>{xTitle}</th>
          <th>Objects</th>
          <th>Share</th>
        </tr>
      </thead>
      <tbody>
        {counts.map((n, k) => (
          <tr key={edges[k]}>
            <td>{formatBin(edges[k]!, edges[k + 1]!)}</td>
            <td>{whole.format(n)}</td>
            <td>{share(n)}</td>
          </tr>
        ))}
        {outside
          .filter(([, n]) => n > 0)
          .map(([label, n]) => (
            <tr key={label}>
              <td>{label}</td>
              <td>{whole.format(n)}</td>
              <td>{share(n)}</td>
            </tr>
          ))}
      </tbody>
    </table>
  );

  return (
    <ChartFrame title={title} caption={caption} table={table} busy={busy} actions={actions} figure={figure} testId={testId}>
      <div ref={box} className={styles.plot}>
        <svg
          width={width}
          height={HEIGHT}
          role="img"
          tabIndex={0}
          aria-label={`${title}: ${whole.format(total)} objects in ${counts.length} bins; use the arrow keys to read them`}
          onMouseMove={(e) => setIndex(binAt(xs, e.clientX - e.currentTarget.getBoundingClientRect().left))}
          onMouseLeave={() => setIndex(null)}
          onBlur={() => setIndex(null)}
          onKeyDown={(e) => {
            if (e.key === "ArrowRight") setIndex((i) => Math.min((i ?? -1) + 1, counts.length - 1));
            if (e.key === "ArrowLeft") setIndex((i) => Math.max((i ?? counts.length) - 1, 0));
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
          {counts.map((n, k) => {
            if (n <= 0) return null;
            const left = xs[k]! + GAP / 2;
            const w = Math.max(1, xs[k + 1]! - xs[k]! - GAP);
            return (
              <path
                key={edges[k]}
                d={barPath(left, w, y(floor), y(n))}
                fill={color.series1}
                stroke={hovered === k ? color.textPrimary : "none"}
                strokeWidth={1.5}
              />
            );
          })}
          <line x1={M.left} x2={width - M.right} y1={HEIGHT - M.bottom} y2={HEIGHT - M.bottom} stroke={color.axis} />
          {xTicks.map((t) => (
            <text key={t} x={x(t)} y={HEIGHT - M.bottom + 16} className={styles.tick} textAnchor="middle">
              {formatTick(t)}
            </text>
          ))}
          <text x={M.left} y={M.top - 6} className={styles.axisTitle}>
            objects{yScale === "log" ? " (log scale)" : ""}
          </text>
          <text x={width - M.right} y={HEIGHT - 2} className={styles.axisTitle} textAnchor="end">
            {xTitle}
          </text>
        </svg>
        {hovered !== null && (
          <Tooltip x={(xs[hovered]! + xs[hovered + 1]!) / 2} y={y(Math.max(counts[hovered]!, floor))} width={width}>
            <strong>{whole.format(counts[hovered]!)} objects</strong>
            <span>{formatBin(edges[hovered]!, edges[hovered + 1]!)}</span>
            <span className={styles.tooltipLabel}>
              {share(counts[hovered]!)} of {whole.format(total)}
            </span>
          </Tooltip>
        )}
      </div>
    </ChartFrame>
  );
}
