"use client";

import { type ReactNode, useEffect, useMemo, useRef, useState } from "react";
import { color } from "@/styles/tokens";
import { ChartFrame, Tooltip } from "./ChartFrame";
import styles from "./Charts.module.css";
import { linearScale, logScale } from "./scales";
import { useWidth } from "./useWidth";

const HEIGHT = 300;
const M = { top: 16, right: 24, bottom: 32, left: 60 };
/** The pointer reads the nearest dot within this many pixels (a 24 px target, not the 4 px dot). */
const HIT_RADIUS = 12;
const DOT_RADIUS = 2;
const DOT_ALPHA = 0.5;

/** Dots in pixels, bucketed in square cells, for nearest-point lookups among thousands. */
export interface PointIndex {
  cell: number;
  px: readonly number[];
  py: readonly number[];
  buckets: Map<string, number[]>;
}

export function indexPoints(px: readonly number[], py: readonly number[], cell: number): PointIndex {
  const buckets = new Map<string, number[]>();
  px.forEach((x, k) => {
    const y = py[k]!;
    if (!Number.isFinite(x) || !Number.isFinite(y)) return;
    const key = `${Math.floor(x / cell)},${Math.floor(y / cell)}`;
    const bucket = buckets.get(key);
    if (bucket) bucket.push(k);
    else buckets.set(key, [k]);
  });
  return { cell, px, py, buckets };
}

/** The dot nearest to (x, y) within the index's cell size, or null: the pointer only has to be
 * closest, not on the dot. */
export function nearestPoint(index: PointIndex, x: number, y: number): number | null {
  const cx = Math.floor(x / index.cell);
  const cy = Math.floor(y / index.cell);
  let best: number | null = null;
  let bestD = index.cell;
  for (let i = cx - 1; i <= cx + 1; i++) {
    for (let j = cy - 1; j <= cy + 1; j++) {
      for (const k of index.buckets.get(`${i},${j}`) ?? []) {
        const d = Math.hypot(index.px[k]! - x, index.py[k]! - y);
        if (d < bestD) {
          bestD = d;
          best = k;
        }
      }
    }
  }
  return best;
}

/** The dots, on a canvas. A component of its own, so that they are drawn whenever a canvas
 * mounts: the frame drops it while the table shows. */
function Dots({ pixels, width }: { pixels: PointIndex; width: number }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const el = canvas.current;
    const context = el?.getContext("2d");
    if (!el || !context) return;
    const ratio = window.devicePixelRatio || 1;
    el.width = Math.round(width * ratio);
    el.height = Math.round(HEIGHT * ratio);
    context.setTransform(ratio, 0, 0, ratio, 0, 0);
    context.clearRect(0, 0, width, HEIGHT);
    context.fillStyle = color.series1;
    context.globalAlpha = DOT_ALPHA;
    context.beginPath();
    pixels.px.forEach((px, k) => {
      const py = pixels.py[k]!;
      if (!Number.isFinite(px)) return;
      context.moveTo(px + DOT_RADIUS, py);
      context.arc(px, py, DOT_RADIUS, 0, 2 * Math.PI);
    });
    context.fill();
  }, [pixels, width]);
  return <canvas ref={canvas} className={styles.layer} style={{ width, height: HEIGHT }} aria-hidden="true" />;
}

export interface ScatterChartProps {
  title: string;
  caption?: string;
  xs: readonly number[];
  ys: readonly number[];
  xDomain: [number, number];
  yDomain: [number, number];
  yScale?: "linear" | "log";
  xTicks: readonly number[];
  yTicks: readonly number[];
  formatX: (value: number) => string;
  formatY: (value: number) => string;
  xTitle: string;
  yTitle: string;
  /** A cell to outline (the most crowded one), in data units. */
  outline?: { x0: number; x1: number; y0: number; y1: number } | null;
  /** The tooltip for dot ``k``: values lead, labels follow. */
  readout: (k: number) => ReactNode;
  describe: string;
  table: ReactNode;
  figure?: string;
  actions?: ReactNode;
  busy?: boolean;
  testId?: string;
}

/**
 * Thousands of dots on canvas, translucent so crowding shows, under an SVG of axes and the
 * pointer's ring; the nearest dot within 12 px is read. The table view says where they crowd.
 */
export function ScatterChart({
  title,
  caption,
  xs,
  ys,
  xDomain,
  yDomain,
  yScale = "linear",
  xTicks,
  yTicks,
  formatX,
  formatY,
  xTitle,
  yTitle,
  outline,
  readout,
  describe,
  table,
  figure,
  actions,
  busy,
  testId,
}: ScatterChartProps) {
  const box = useRef<HTMLDivElement>(null);
  const width = useWidth(box);
  const [hover, setHover] = useState<number | null>(null);

  const x = linearScale(xDomain, [M.left, width - M.right]);
  const y = (yScale === "log" ? logScale : linearScale)(yDomain, [HEIGHT - M.bottom, M.top]);
  const [ylo, yhi] = [Math.min(...yDomain), Math.max(...yDomain)];
  // Pixels of every dot inside the domain (NaN for the rest), and their index.
  const pixels = useMemo(() => {
    const sx = linearScale(xDomain, [M.left, width - M.right]);
    const sy = (yScale === "log" ? logScale : linearScale)(yDomain, [HEIGHT - M.bottom, M.top]);
    const px: number[] = [];
    const py: number[] = [];
    xs.forEach((v, k) => {
      const w = ys[k]!;
      const shown = w >= Math.min(...yDomain) && w <= Math.max(...yDomain);
      px.push(shown ? sx(v) : NaN);
      py.push(shown ? sy(w) : NaN);
    });
    return indexPoints(px, py, HIT_RADIUS);
  }, [xs, ys, xDomain, yDomain, yScale, width]);

  const hovered = hover !== null && Number.isFinite(pixels.px[hover]) ? hover : null;

  return (
    <ChartFrame title={title} caption={caption} table={table} figure={figure} actions={actions} busy={busy} testId={testId}>
      <div ref={box} className={styles.plot}>
        <svg width={width} height={HEIGHT} aria-hidden="true">
          {yTicks.map((t) => (
            <g key={`y${t}`}>
              <line x1={M.left} x2={width - M.right} y1={y(t)} y2={y(t)} stroke={color.gridline} />
              <text x={M.left - 8} y={y(t)} className={styles.tick} textAnchor="end" dominantBaseline="middle">
                {formatY(t)}
              </text>
            </g>
          ))}
          {xTicks.map((t) => (
            <g key={`x${t}`}>
              <line x1={x(t)} x2={x(t)} y1={M.top} y2={HEIGHT - M.bottom} stroke={color.gridline} />
              <text x={x(t)} y={HEIGHT - M.bottom + 16} className={styles.tick} textAnchor="middle">
                {formatX(t)}
              </text>
            </g>
          ))}
          <line x1={M.left} x2={width - M.right} y1={HEIGHT - M.bottom} y2={HEIGHT - M.bottom} stroke={color.axis} />
          <text x={M.left} y={M.top - 6} className={styles.axisTitle}>
            {yTitle}
          </text>
          <text x={width - M.right} y={HEIGHT - 2} className={styles.axisTitle} textAnchor="end">
            {xTitle}
          </text>
        </svg>
        <Dots pixels={pixels} width={width} />
        <svg
          width={width}
          height={HEIGHT}
          className={styles.layer}
          role="img"
          aria-label={describe}
          onMouseMove={(e) => {
            const r = e.currentTarget.getBoundingClientRect();
            setHover(nearestPoint(pixels, e.clientX - r.left, e.clientY - r.top));
          }}
          onMouseLeave={() => setHover(null)}
        >
          {outline && (
            <rect
              x={Math.min(x(outline.x0), x(outline.x1))}
              y={Math.min(y(Math.min(Math.max(outline.y1, ylo), yhi)), y(Math.min(Math.max(outline.y0, ylo), yhi)))}
              width={Math.abs(x(outline.x1) - x(outline.x0))}
              height={Math.abs(y(Math.min(Math.max(outline.y0, ylo), yhi)) - y(Math.min(Math.max(outline.y1, ylo), yhi)))}
              fill="none"
              stroke={color.textPrimary}
              strokeWidth={1.5}
            />
          )}
          {hovered !== null && (
            <circle cx={pixels.px[hovered]} cy={pixels.py[hovered]} r={5} fill="none" stroke={color.textPrimary} strokeWidth={1.5} />
          )}
        </svg>
        {hovered !== null && (
          <Tooltip x={pixels.px[hovered]!} y={pixels.py[hovered]!} width={width}>
            {readout(hovered)}
          </Tooltip>
        )}
      </div>
    </ChartFrame>
  );
}
