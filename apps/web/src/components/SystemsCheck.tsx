"use client";

import type { Health } from "@/lib/api/client";
import { type HealthState, useHealth } from "@/lib/api/useHealth";
import { STATUS_LABEL, StatusGlyph } from "./StatusGlyph";
import styles from "./SystemsCheck.module.css";

function dependencyVersion(health: Health, name: string): string {
  return health.dependencies.find((d) => d.name === name)?.version ?? "not installed";
}

function Rows({ state }: { state: Extract<HealthState, { health: Health }> }) {
  const { health, latencyMs } = state;
  return (
    <>
      <div className={styles.row}>
        <dt>ORBITAL API</dt>
        <dd>
          v<span data-testid="api-version">{health.version}</span>
        </dd>
      </div>
      <div className={styles.row}>
        <dt>Round trip</dt>
        <dd>{Math.max(1, Math.round(latencyMs))} ms</dd>
      </div>
      <div className={styles.row}>
        <dt>Orbital core</dt>
        <dd>
          aerospace-mcp {dependencyVersion(health, "aerospace-mcp")}
          <span className={styles.detail}>
            <StatusGlyph kind={health.native_core ? "online" : "offline"} size={8} />
            native core {health.native_core ? "operational" : "unavailable"}
          </span>
        </dd>
      </div>
      <div className={styles.row}>
        <dt>Local storage</dt>
        <dd>
          SQLite
          <span className={styles.detail} data-testid="storage-status">
            <StatusGlyph kind={health.storage.ok ? "online" : "offline"} size={8} />
            {health.storage.ok
              ? `ready, schema version ${health.storage.schema_version}`
              : "unavailable: check ORBITAL_DATA_DIR"}
          </span>
        </dd>
      </div>
    </>
  );
}

/** The M0 systems check: proves the browser → Next.js → FastAPI path works. */
export function SystemsCheck() {
  const state = useHealth();
  return (
    <section className={styles.panel} aria-labelledby="systems-check-title">
      <header className={styles.header}>
        <h1 id="systems-check-title" className={styles.title}>
          Systems check
        </h1>
        <span className={styles.status} data-testid="api-link-status">
          <StatusGlyph kind={state.kind} />
          {STATUS_LABEL[state.kind]}
        </span>
      </header>
      <dl className={styles.list}>
        {"health" in state && <Rows state={state} />}
        {state.kind === "offline" && (
          <div className={styles.row}>
            <dt>API link</dt>
            <dd>
              Cannot reach the ORBITAL API. {state.reason}
              <span className={styles.detail}>
                Start it with <code>pnpm dev:api</code>
              </span>
            </dd>
          </div>
        )}
        {state.kind === "checking" && (
          <div className={styles.row}>
            <dt>API link</dt>
            <dd>Contacting the ORBITAL API…</dd>
          </div>
        )}
      </dl>
    </section>
  );
}
