"use client";

import { type ReactNode, useState } from "react";
import styles from "./Charts.module.css";

/** A chart card: title, caption, the chart, and its table view (the accessible twin). */
export function ChartFrame({
  title,
  caption,
  legend,
  table,
  children,
  busy = false,
  actions,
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
  testId?: string;
}) {
  const [showTable, setShowTable] = useState(false);
  return (
    <figure className={styles.frame} data-busy={busy || undefined} data-testid={testId}>
      <figcaption className={styles.head}>
        <span className={styles.title}>{title}</span>
        {caption && <span className={styles.caption}>{caption}</span>}
        {actions}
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
