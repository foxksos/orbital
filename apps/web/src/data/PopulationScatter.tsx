"use client";

import type { ReactNode } from "react";
import chartStyles from "@/charts/Charts.module.css";
import { ScatterChart } from "@/charts/ScatterChart";
import { axisFormatter } from "@/charts/scales";
import { type CatalogView, type Cell, scatterFigure, useScatter } from "./catalogApi";
import styles from "./Catalog.module.css";
import { formatNumber } from "./format";

const LOW = { domain: [100, 2_000] as [number, number], ticks: [100, 500, 1_000, 1_500, 2_000] };
const ALL = { domain: [100, 1_000_000] as [number, number], ticks: [100, 1_000, 10_000, 100_000, 1_000_000] };
const INCLINATION_TICKS = [0, 30, 60, 90, 120, 150, 180];
const compactKm = axisFormatter(ALL.ticks);

/** "3,769 objects at 450–475 km, 52–54°" */
export function cellText(cell: Cell): string {
  return `${formatNumber(cell.count)} objects at ${formatNumber(cell.altitude_min_km)}–${formatNumber(cell.altitude_max_km)} km, ${cell.inclination_min_deg}–${cell.inclination_max_deg}°`;
}

/** Each object of the view on the inclination-altitude plane; the table says where they crowd. */
export function PopulationScatter({
  view,
  scope,
  actions,
}: {
  view: CatalogView;
  scope: "low" | "all";
  actions: ReactNode;
}) {
  const scatter = useScatter(view, true);
  if (scatter.isError) return <p role="alert">{scatter.error.message}</p>;
  const data = scatter.data;
  if (!data) return <p className={styles.meta}>Placing every object…</p>;

  const axis = scope === "low" ? LOW : ALL;
  const ys = data.mean_altitude_km;
  const shown = ys.filter((v) => v >= axis.domain[0] && v <= axis.domain[1]).length;
  const outside = data.total - shown;
  const cells = scope === "low" ? data.densest_low : data.densest_all;
  const top = cells[0];
  const percent = (n: number) => (data.total ? `${((100 * n) / data.total).toFixed(1)}%` : "–");

  const table = (
    <table className={chartStyles.table}>
      <caption className={styles.meta}>
        The most crowded cells ({scope === "low" ? "25 km" : "ten altitude bins a decade"} × 2°). Every object is in the
        Objects view and its CSV export.
      </caption>
      <thead>
        <tr>
          <th>Mean altitude</th>
          <th>Inclination</th>
          <th>Objects</th>
          <th>Share</th>
        </tr>
      </thead>
      <tbody>
        {cells.map((c) => (
          <tr key={`${c.altitude_min_km}-${c.inclination_min_deg}`}>
            <td>
              {formatNumber(c.altitude_min_km)}–{formatNumber(c.altitude_max_km)} km
            </td>
            <td>
              {c.inclination_min_deg}–{c.inclination_max_deg}°
            </td>
            <td>{formatNumber(c.count)}</td>
            <td>{percent(c.count)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );

  return (
    <ScatterChart
      title="Inclination and mean altitude"
      caption={
        `Each dot an object; ${scope === "low" ? "low orbits, 100–2,000 km" : "every orbit, altitude on a log scale"}` +
        (outside ? `; ${formatNumber(outside)} outside this range or without a mean orbit` : "") +
        (top ? `. Outlined: ${cellText(top)}` : "")
      }
      xs={data.inclination_deg}
      ys={ys}
      xDomain={[0, 180]}
      yDomain={axis.domain}
      yScale={scope === "low" ? "linear" : "log"}
      xTicks={INCLINATION_TICKS}
      yTicks={axis.ticks}
      formatX={(v) => `${v}°`}
      formatY={scope === "low" ? formatNumber : compactKm}
      xTitle="inclination, °"
      yTitle={`mean altitude, km${scope === "low" ? "" : " (log scale)"}`}
      outline={
        top
          ? { x0: top.inclination_min_deg, x1: top.inclination_max_deg, y0: top.altitude_min_km, y1: top.altitude_max_km }
          : null
      }
      readout={(k) => (
        <>
          <strong>{data.object_name[k]}</strong>
          <span>
            {data.inclination_deg[k]!.toFixed(2)}°, {formatNumber(data.mean_altitude_km[k]!)} km
          </span>
          <span className={chartStyles.tooltipLabel}>NORAD {data.norad_id[k]}</span>
        </>
      )}
      describe={`${formatNumber(shown)} objects by inclination and mean altitude${top ? `; the most crowded cell holds ${cellText(top)}` : ""}`}
      table={table}
      figure={scatterFigure(view, scope)}
      actions={actions}
      busy={scatter.isFetching}
      testId="scatter-chart"
    />
  );
}
