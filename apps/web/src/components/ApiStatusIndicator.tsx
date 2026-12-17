"use client";

import { useHealth } from "@/lib/api/useHealth";
import styles from "./ApiStatusIndicator.module.css";
import { STATUS_LABEL, StatusGlyph } from "./StatusGlyph";

/** Compact API status for the top bar. */
export function ApiStatusIndicator() {
  const state = useHealth();
  return (
    <div className={styles.indicator} role="status" aria-live="polite">
      <StatusGlyph kind={state.kind} />
      <span className={styles.label}>API {STATUS_LABEL[state.kind]}</span>
      {"health" in state && <span className={styles.version}>v{state.health.version}</span>}
    </div>
  );
}
