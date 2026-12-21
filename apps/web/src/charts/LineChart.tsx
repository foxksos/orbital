"use client";

import { type ReactNode, useRef, useState } from "react";
import { color } from "@/styles/tokens";
import { ChartFrame, Tooltip } from "./ChartFrame";
import styles from "./Charts.module.css";
import { linearScale, logScale, nearestIndex } from "./scales";
import { useWidth } from "./useWidth";

/** One line: a value for each of the chart's shared x values. */
export interface LineSeries {
  key: string;
  label: string;
  color: string;
  ys: readonly number[];
}

/** A dashed reference line across (y) or through (x) the plot, ending in its name. */
export interface Reference {
  axis: "x" | "y";
  value: number;
  label: string;
}

/** A point marked on the plot: a ringed dot, optionally named. */
export interface Marked {
  x: number;
  y: number;
  color: string;
  label?: string;
}

export interface LineChartProps {
  title: string;
  caption?: string;
  /** The shared x values (ms for a time axis), ascending. */
  xs: readonly number[];
  series: LineSeries[];
  /** "stems": each value of the first series is a dot on a stem from ``stemFrom`` (no line). */
  mode?: "line" | "stems";
  stemFrom?: number;
  xDomain: [number, number];
  yDomain: [number, number];
  yScale?: "linear" | "log";
  xTicks: readonly number[];
  yTicks: readonly number[];
  formatX: (value: number) => string;
  formatY: (value: number) => string;
  xTitle: string;
  yTitle: string;
  references?: Reference[];
  marks?: Marked[];
  /** Name each series at its line's right end (the identity is never color alone). */
  endLabels?: boolean;
  /** The tooltip for the values at index ``k``: values lead, labels follow. */
  readout: (k: number) => ReactNode;
  /** What the chart shows, for screen readers. */
  describe: string;
  table: ReactNode;
  legend?: ReactNode;
  figure?: string;
  actions?: ReactNode;
  busy?: boolean;
  testId?: string;
  height?: number;
}

/** Lines (or stems) over a shared x axis: a crosshair finds the nearest x, the arrow keys step. */
export function LineChart({
  title,
  caption,
  xs,
  series,
  mode = "line",
  stemFrom = 0,
  xDomain,
  yDomain,
  yScale = "linear",
  xTicks,
  yTicks,
  formatX,
  formatY,
  xTitle,
  yTitle,
  references = [],
  marks = [],
  endLabels = false,
  readout,
  describe,
  table,
  legend,
  figure,
  actions,
  busy,
  testId,
  height = 220,
}: LineChartProps) {
  const box = useRef<HTMLDivElement>(null);
  const width = useWidth(box);
  const [index, setIndex] = useState<number | null>(null);
  const M = { top: 16, right: endLabels ? 72 : 24, bottom: 32, left: 60 };

  const x = linearScale(xDomain, [M.left, width - M.right]);
  const y = (yScale === "log" ? logScale : linearScale)(yDomain, [height - M.bottom, M.top]);
  const inside = (v: number) => v >= Math.min(...yDomain) && v <= Math.max(...yDomain);
  const path = (ys: readonly number[]) =>
    ys.map((v, k) => `${k ? "L" : "M"}${x(xs[k]!).toFixed(1)},${y(v).toFixed(1)}`).join("");
  const hovered = index !== null && index < xs.length ? index : null;

  const pick = (clientX: number, left: number) => {
    if (!xs.length) return;
    const value = xDomain[0] + ((clientX - left - M.left) / (width - M.left - M.right)) * (xDomain[1] - xDomain[0]);
    setIndex(nearestIndex([...xs], value));
  };

  return (
    <ChartFrame title={title} caption={caption} table={table} legend={legend} figure={figure} actions={actions} busy={busy} testId={testId}>
      <div ref={box} className={styles.plot}>
        <svg
          width={width}
          height={height}
          role="img"
          tabIndex={0}
          aria-label={`${describe}; use the arrow keys to read values`}
          onMouseMove={(e) => pick(e.clientX, e.currentTarget.getBoundingClientRect().left)}
          onMouseLeave={() => setIndex(null)}
          onBlur={() => setIndex(null)}
          onKeyDown={(e) => {
            if (e.key === "ArrowRight") setIndex((i) => Math.min((i ?? -1) + 1, xs.length - 1));
            if (e.key === "ArrowLeft") setIndex((i) => Math.max((i ?? xs.length) - 1, 0));
          }}
        >
          {yTicks.map((t) => (
            <g key={`y${t}`}>
              <line x1={M.left} x2={width - M.right} y1={y(t)} y2={y(t)} stroke={color.gridline} />
              <text x={M.left - 8} y={y(t)} className={styles.tick} textAnchor="end" dominantBaseline="middle">
                {formatY(t)}
              </text>
            </g>
          ))}
          <line x1={M.left} x2={width - M.right} y1={height - M.bottom} y2={height - M.bottom} stroke={color.axis} />
          {xTicks.map((t) => (
            <text key={`x${t}`} x={x(t)} y={height - M.bottom + 16} className={styles.tick} textAnchor="middle">
              {formatX(t)}
            </text>
          ))}
          <text x={M.left} y={M.top - 6} className={styles.axisTitle}>
            {yTitle}
          </text>
          <text x={width - M.right} y={height - 2} className={styles.axisTitle} textAnchor="end">
            {xTitle}
          </text>
          {references.map((r) =>
            r.axis === "y" ? (
              <g key={`ry${r.value}`}>
                <line
                  x1={M.left}
                  x2={width - M.right}
                  y1={y(r.value)}
                  y2={y(r.value)}
                  stroke={color.textSecondary}
                  strokeWidth={1.5}
                  strokeDasharray="6 4"
                />
                <text x={width - M.right} y={y(r.value) - 5} className={styles.refLabel} textAnchor="end">
                  {r.label}
                </text>
              </g>
            ) : (
              <g key={`rx${r.value}`}>
                <line
                  x1={x(r.value)}
                  x2={x(r.value)}
                  y1={M.top}
                  y2={height - M.bottom}
                  stroke={color.textSecondary}
                  strokeWidth={1.5}
                  strokeDasharray="6 4"
                />
                <text
                  x={x(r.value) + (x(r.value) > width - 140 ? -5 : 5)}
                  y={M.top + 10}
                  className={styles.refLabel}
                  textAnchor={x(r.value) > width - 140 ? "end" : "start"}
                >
                  {r.label}
                </text>
              </g>
            ),
          )}
          {mode === "line" &&
            series.map((s) => (
              <path
                key={s.key}
                d={path(s.ys)}
                fill="none"
                stroke={s.color}
                strokeWidth={2}
                strokeLinejoin="round"
                strokeLinecap="round"
              />
            ))}
          {mode === "stems" &&
            series[0]?.ys.map((v, k) => (
              <g key={xs[k]}>
                <line x1={x(xs[k]!)} x2={x(xs[k]!)} y1={y(stemFrom)} y2={y(v)} stroke={series[0]!.color} strokeWidth={2} />
                <circle
                  cx={x(xs[k]!)}
                  cy={y(v)}
                  r={4}
                  fill={series[0]!.color}
                  stroke={hovered === k ? color.textPrimary : color.panel}
                  strokeWidth={2}
                />
              </g>
            ))}
          {endLabels &&
            mode === "line" &&
            series.map((s) => {
              const last = s.ys.at(-1);
              if (last === undefined || !inside(last)) return null;
              return (
                <text key={`end${s.key}`} x={x(xs.at(-1)!) + 6} y={y(last)} className={styles.pointLabel} dominantBaseline="middle">
                  {s.label}
                </text>
              );
            })}
          {marks.map((m) => (
            <g key={`m${m.x},${m.y}`}>
              <circle cx={x(m.x)} cy={y(m.y)} r={4.5} fill={m.color} stroke={color.panel} strokeWidth={2} />
              {m.label && (
                // Beside the point, on whichever side has room.
                <text
                  x={x(m.x) + (x(m.x) > width - 140 ? -8 : 8)}
                  y={y(m.y) + (y(m.y) < M.top + 14 ? 14 : -8)}
                  textAnchor={x(m.x) > width - 140 ? "end" : "start"}
                  className={styles.pointLabelStrong}
                >
                  {m.label}
                </text>
              )}
            </g>
          ))}
          {hovered !== null && (
            <g>
              <line x1={x(xs[hovered]!)} x2={x(xs[hovered]!)} y1={M.top} y2={height - M.bottom} stroke={color.textMuted} strokeWidth={1} />
              {mode === "line" &&
                series.map((s) =>
                  inside(s.ys[hovered]!) ? (
                    <circle key={`h${s.key}`} cx={x(xs[hovered]!)} cy={y(s.ys[hovered]!)} r={4} fill={s.color} stroke={color.panel} strokeWidth={2} />
                  ) : null,
                )}
            </g>
          )}
        </svg>
        {hovered !== null && (
          <Tooltip x={x(xs[hovered]!)} y={y(series[0]?.ys[hovered] ?? yDomain[1])} width={width}>
            {readout(hovered)}
          </Tooltip>
        )}
      </div>
    </ChartFrame>
  );
}
