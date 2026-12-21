"use client";

import { useRef, useState } from "react";
import { ChartFrame, Tooltip } from "@/charts/ChartFrame";
import chartStyles from "@/charts/Charts.module.css";
import { HistogramChart } from "@/charts/HistogramChart";
import { axisFormatter, linearScale } from "@/charts/scales";
import { useWidth } from "@/charts/useWidth";
import { color } from "@/styles/tokens";
import { type CatalogView, reportSpec, type StatisticsResponse, statisticsFigure, useStatistics } from "./catalogApi";
import styles from "./Catalog.module.css";
import { formatNumber } from "./format";
import { ReportForm } from "@/reports/ReportForm";
import { PopulationScatter } from "./PopulationScatter";

type RegimeCount = StatisticsResponse["regimes"][number];

const ROW = 28;
const BAR = 16;
const LEFT = 64;
const RIGHT = 120;

/** A bar from x0 rightwards to x1, its far end rounded. */
function hbarPath(x0: number, x1: number, y: number, h: number, r = 4): string {
  const k = Math.max(0, Math.min(r, h / 2, x1 - x0));
  return `M${x0},${y}H${x1 - k}Q${x1},${y} ${x1},${y + k}V${y + h - k}Q${x1},${y + h} ${x1 - k},${y + h}H${x0}Z`;
}

const percent = (n: number, total: number) => (total ? `${((100 * n) / total).toFixed(1)}%` : "–");

/** Objects per orbital regime: one bar each, counts written beside them. */
export function RegimeBars({
  regimes,
  total,
  busy,
  figure,
}: {
  regimes: RegimeCount[];
  total: number;
  busy?: boolean;
  figure?: string;
}) {
  const box = useRef<HTMLDivElement>(null);
  const width = useWidth(box, 360);
  const [index, setIndex] = useState<number | null>(null);
  const height = regimes.length * ROW + 8;
  const x = linearScale([0, Math.max(1, ...regimes.map((r) => r.count))], [LEFT, width - RIGHT]);
  const hovered = index === null ? null : regimes[index];

  const table = (
    <table className={chartStyles.table}>
      <thead>
        <tr>
          <th>Regime</th>
          <th>Objects</th>
          <th>Share</th>
          <th>Definition</th>
        </tr>
      </thead>
      <tbody>
        {regimes.map((r) => (
          <tr key={r.regime}>
            <td>{r.regime}</td>
            <td>{formatNumber(r.count)}</td>
            <td>{percent(r.count, total)}</td>
            <td style={{ textAlign: "left" }}>{r.definition}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );

  return (
    <ChartFrame
      title="Orbital regimes"
      caption="From each element set's mean orbit"
      table={table}
      busy={busy}
      figure={figure}
      testId="regime-chart"
    >
      <div ref={box} className={chartStyles.plot}>
        <svg
          width={width}
          height={height}
          role="img"
          tabIndex={0}
          aria-label={`Objects per regime: ${regimes.map((r) => `${r.regime} ${r.count}`).join(", ")}`}
          onMouseLeave={() => setIndex(null)}
          onBlur={() => setIndex(null)}
          onKeyDown={(e) => {
            if (e.key === "ArrowDown") setIndex((i) => Math.min((i ?? -1) + 1, regimes.length - 1));
            if (e.key === "ArrowUp") setIndex((i) => Math.max((i ?? regimes.length) - 1, 0));
          }}
        >
          {regimes.map((r, k) => {
            const top = 4 + k * ROW;
            return (
              // The whole row is the hover target (28 px tall).
              <g key={r.regime} onMouseEnter={() => setIndex(k)}>
                <rect x={0} y={top} width={width} height={ROW} fill="transparent" />
                <text x={LEFT - 10} y={top + ROW / 2} className={chartStyles.tick} textAnchor="end" dominantBaseline="middle">
                  {r.regime}
                </text>
                {r.count > 0 && (
                  <path
                    d={hbarPath(LEFT, x(r.count), top + (ROW - BAR) / 2, BAR)}
                    fill={color.series1}
                    stroke={index === k ? color.textPrimary : "none"}
                    strokeWidth={1.5}
                  />
                )}
                <text x={x(r.count) + 8} y={top + ROW / 2} className={chartStyles.pointLabel} dominantBaseline="middle">
                  {formatNumber(r.count)} · {percent(r.count, total)}
                </text>
              </g>
            );
          })}
          <line x1={LEFT} x2={LEFT} y1={4} y2={height - 4} stroke={color.axis} />
        </svg>
        {hovered && index !== null && (
          <Tooltip x={Math.min(x(hovered.count), width - 200)} y={4 + index * ROW} width={width}>
            <strong>
              {formatNumber(hovered.count)} {hovered.regime}
            </strong>
            <span className={chartStyles.tooltipLabel}>{hovered.definition}</span>
          </Tooltip>
        )}
      </div>
    </ChartFrame>
  );
}

const km = (v: number) => `${formatNumber(v)} km`;
const LOG_TICKS = [100, 1_000, 10_000, 100_000, 1_000_000];
/** "100", "1K", "10K", "100K", "1M". */
const compactKm = axisFormatter(LOG_TICKS);

/** One switch for both charts that have an altitude axis, so they always show the same range. */
function ScopeSwitch({ scope, onScope }: { scope: "low" | "all"; onScope: (scope: "low" | "all") => void }) {
  return (
    <span className={styles.scope} role="group" aria-label="Altitude range">
      <button type="button" aria-pressed={scope === "low"} onClick={() => onScope("low")}>
        Low orbits
      </button>
      <button type="button" aria-pressed={scope === "all"} onClick={() => onScope("all")}>
        All
      </button>
    </span>
  );
}

/** The filtered population: regimes, mean altitude and inclination, with what falls outside. */
export function Population({ view, enabled }: { view: CatalogView; enabled: boolean }) {
  const stats = useStatistics(view, enabled);
  const [scope, setScope] = useState<"low" | "all">("low");
  if (stats.isError) return <p role="alert">{stats.error.message}</p>;
  const data = stats.data;
  if (!data) return <p className={styles.meta}>Counting…</p>;
  if (data.total === 0) return <p className={styles.meta}>No objects match these filters.</p>;

  const low = data.altitude_low;
  const all = data.altitude;
  const altitude = scope === "low" ? low : all;
  const busy = stats.isFetching;
  const outsideLow = low.below + low.above + low.unknown;

  return (
    <div className={styles.population} data-testid="population">
      <p className={styles.meta} data-testid="population-summary">
        {formatNumber(data.total)} objects
        {data.median_altitude_km !== null && ` · median mean altitude ${km(data.median_altitude_km)}`} ·{" "}
        {formatNumber(data.stale)} element sets older than 3 days
      </p>
      <div className={styles.charts}>
        <RegimeBars regimes={data.regimes} total={data.total} busy={busy} figure={statisticsFigure(view, "regimes")} />
        <HistogramChart
          title="Inclination"
          caption="2° bins: 0° equatorial and prograde, 90° polar, beyond 90° retrograde"
          edges={data.inclination.edges}
          counts={data.inclination.counts}
          xScale="linear"
          xTicks={[0, 30, 60, 90, 120, 150, 180]}
          formatTick={(v) => `${v}°`}
          xTitle="inclination, °"
          formatBin={(a, b) => `${a}–${b}°`}
          total={data.total}
          busy={busy}
          figure={statisticsFigure(view, "inclination")}
          testId="inclination-chart"
        />
      </div>
      <HistogramChart
        title="Mean altitude"
        caption={
          scope === "low"
            ? `Low orbits in 25-km bins${outsideLow ? `; ${formatNumber(outsideLow)} objects outside 100–2,000 km are not shown` : ""}`
            : "Every orbit, both axes on log scales (ten bins per decade): low orbits, navigation constellations, the geostationary ring"
        }
        edges={altitude.edges}
        counts={altitude.counts}
        xScale={scope === "low" ? "linear" : "log"}
        yScale={scope === "low" ? "linear" : "log"}
        xTicks={scope === "low" ? [100, 500, 1_000, 1_500, 2_000] : LOG_TICKS}
        formatTick={scope === "low" ? formatNumber : compactKm}
        xTitle="mean altitude, km"
        formatBin={(a, b) => `${formatNumber(a)}–${formatNumber(b)} km`}
        total={data.total}
        outside={[
          [`Below ${km(altitude.edges[0]!)}`, altitude.below],
          [`Above ${km(altitude.edges[altitude.edges.length - 1]!)}`, altitude.above],
          ["No mean orbit", altitude.unknown],
        ]}
        busy={busy}
        figure={statisticsFigure(view, "altitude", scope)}
        testId="altitude-chart"
        actions={<ScopeSwitch scope={scope} onScope={setScope} />}
      />
      <PopulationScatter view={view} scope={scope} actions={<ScopeSwitch scope={scope} onScope={setScope} />} />
      <p className={styles.meta}>{data.model}</p>
      <ReportForm spec={() => reportSpec(view, data.snapshot.id)} contents="these counts, charts and every object behind them" />
    </div>
  );
}
