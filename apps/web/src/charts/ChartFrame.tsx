"use client";

import { type ReactNode, useState } from "react";
import styles from "./Charts.module.css";
import { figureHref } from "./figure";

/** Download links for the chart as a report figure, drawn by the API (SVG and PNG). */
export function FigureLinks({ href, title }: { href: string; title: string }) {
  return (
    <span className={styles.figureLinks} role="group" aria-label={`${title} as a figure`}>
      <span className={styles.figureLabel} aria-hidden="true">
        Figure
      </span>
      <a href={figureHref(href, "svg")} download title="Vector figure for reports, drawn by the API">
        SVG
      </a>
      <a href={figureHref(href, "png")} download title="Image at 200 dpi, drawn by the API">
        PNG
      </a>
    </span>
  );
}

/** A chart card: title, caption, the chart, its table view (the accessible twin) and, when it
 * has one, its figure for reports. */
export function ChartFrame({
  title,
  caption,
  legend,
  table,
  children,
  busy = false,
  actions,
  figure,
  testId,
}: {
  title: string;
  caption?: string;
  legend?: ReactNode;
  table: ReactNode;
  children: ReactNode;
  busy?: boolean;
  /** Controls beside the table toggle (a scope or scale switch). */
  actions?: ReactNode;
  /** The chart's figure endpoint with its query (`/api/v1/…/figure?…`), without a format. */
  figure?: string;
  testId?: string;
}) {
  const [showTable, setShowTable] = useState(false);
  return (
    <figure className={styles.frame} data-busy={busy || undefined} data-testid={testId}>
      <figcaption className={styles.head}>
        <span className={styles.title}>{title}</span>
        {caption && <span className={styles.caption}>{caption}</span>}
        {actions}
        {figure && <FigureLinks href={figure} title={title} />}
        <button
          type="button"
          className={styles.tableToggle}
          aria-pressed={showTable}
          onClick={() => setShowTable(!showTable)}
        >
          {showTable ? "Chart" : "Table"}
        </button>
      </figcaption>
      {legend && !showTable && <div className={styles.legend}>{legend}</div>}
      {showTable ? <div className={styles.tableWrap}>{table}</div> : children}
    </figure>
  );
}

/** A floating readout; values lead, labels follow. */
export function Tooltip({ x, y, width, children }: { x: number; y: number; width: number; children: ReactNode }) {
  const left = Math.min(Math.max(x + 12, 4), width - 180);
  return (
    <div className={styles.tooltip} style={{ left, top: Math.max(y - 12, 0) }} role="status">
      {children}
    </div>
  );
}
