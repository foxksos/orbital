"use client";

import { useQuery } from "@tanstack/react-query";
import { createApiClient } from "@/lib/api/client";
import type { components } from "@/lib/api/schema";
import { CatalogExplorer } from "./CatalogExplorer";
import { formatBytes, formatDuration, formatWhen, OUTCOME_LABEL } from "./format";
import styles from "./Data.module.css";

type Source = components["schemas"]["Source"];

function useSources() {
  return useQuery({
    queryKey: ["sources"],
    queryFn: async () => {
      const { data } = await createApiClient().GET("/v1/sources");
      if (!data) throw new Error("sources unavailable");
      return data.sources;
    },
  });
}

function useFetches() {
  return useQuery({
    queryKey: ["fetches"],
    queryFn: async () => {
      const { data } = await createApiClient().GET("/v1/fetches", { params: { query: { limit: 50 } } });
      if (!data) throw new Error("download log unavailable");
      return data;
    },
  });
}

function rulesText(source: Source): string[] {
  const r = source.rules;
  const lines = [
    `At most one request every ${formatDuration(r.min_interval_s)}.`,
    `A URL fetched less than ${formatDuration(r.fresh_for_s)} ago is served from the local copy.`,
    `After a server error (HTTP 5xx), no requests for ${formatDuration(r.server_error_pause_s)}.`,
  ];
  if (r.stop_statuses.length > 0) {
    lines.push(
      `HTTP ${r.stop_statuses.join(", ")} is not retried for ${formatDuration(r.stop_for_s)}.`,
    );
  }
  lines.push(`Paused after ${r.max_errors} HTTP errors in ${formatDuration(r.error_window_s)}.`);
  return lines;
}

function SourceCard({ source }: { source: Source }) {
  const { state } = source;
  return (
    <section className={styles.card} aria-labelledby={`source-${source.name}`} data-testid="source-card">
      <header className={styles.cardHeader}>
        <h3 id={`source-${source.name}`}>{source.title}</h3>
        <span className={styles.state} data-state={state.status}>
          {state.status === "ready" ? "Ready" : "Paused"}
        </span>
      </header>
      <p>{source.provides}</p>
      {state.status === "paused" && state.paused_until && (
        <p className={styles.paused} role="status">
          Paused until {formatWhen(state.paused_until)}: {state.paused_reason}
        </p>
      )}
      <ul className={styles.rules}>
        {rulesText(source).map((line) => (
          <li key={line}>{line}</li>
        ))}
      </ul>
      <dl className={styles.facts}>
        <div>
          <dt>License</dt>
          <dd>{source.license}</dd>
        </div>
        <div>
          <dt>Cite as</dt>
          <dd>{source.citation}</dd>
        </div>
        <div>
          <dt>Last request</dt>
          <dd>{state.last_request_at ? formatWhen(state.last_request_at) : "Never"}</dd>
        </div>
      </dl>
      <p className={styles.meta}>
        {source.notes}{" "}
        <a href={source.rules_url} target="_blank" rel="noopener noreferrer">
          The source&apos;s rules
        </a>
      </p>
    </section>
  );
}

/** /data: the satellite catalog, the public sources ORBITAL downloads from, their rules, and the download log. */
export function DataSources() {
  const sources = useSources();
  const fetches = useFetches();

  if (sources.isError) {
    return <p className={styles.page}>The data sources need the ORBITAL API, which is unreachable.</p>;
  }
  return (
    <article className={styles.page}>
      <h1 className={styles.title}>Data</h1>
      <p className={styles.lead}>
        Public aerospace data, downloaded when you ask or on a schedule you choose, within each source&apos;s
        published rules, and logged with its source, time, license and checksum.
      </p>

      <h2 className={styles.heading}>Satellite catalog</h2>
      <CatalogExplorer />

      <h2 className={styles.heading}>Sources</h2>
      {sources.data ? (
        <div className={styles.cards}>
          {sources.data.map((s) => (
            <SourceCard key={s.name} source={s} />
          ))}
        </div>
      ) : (
        <p>Loading the sources…</p>
      )}

      <h2 className={styles.heading} id="download-log">
        Download log
      </h2>
      {fetches.data && fetches.data.total === 0 && (
        <p data-testid="empty-log">
          No downloads yet. Download a satellite group above, or add papers in the Library.
        </p>
      )}
      {fetches.data && fetches.data.total > 0 && (
        <div className="scroll-x" tabIndex={0} role="group" aria-label="Download log">
          <table className={styles.table} data-testid="download-log">
            <thead>
              <tr>
                <th>Time</th>
                <th>Source</th>
                <th>Outcome</th>
                <th>URL</th>
                <th className={styles.num}>Size</th>
                <th>SHA-256</th>
              </tr>
            </thead>
            <tbody>
              {fetches.data.fetches.map((f) => (
                <tr key={f.id}>
                  <td className={styles.nowrap}>{formatWhen(f.requested_at)}</td>
                  <td>{f.source}</td>
                  <td>
                    {OUTCOME_LABEL[f.outcome] ?? f.outcome}
                    {f.http_status && f.outcome !== "downloaded" ? ` (${f.http_status})` : ""}
                    {f.detail && <span className={styles.detail}>{f.detail}</span>}
                  </td>
                  <td className={styles.url}>{f.url}</td>
                  <td className={styles.num}>{f.bytes !== null ? formatBytes(f.bytes) : ""}</td>
                  <td className={styles.mono}>{f.sha256 ? f.sha256.slice(0, 12) : ""}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {fetches.data && fetches.data.total > fetches.data.fetches.length && (
        <p className={styles.meta}>
          Showing the newest {fetches.data.fetches.length} of {fetches.data.total} entries.
        </p>
      )}
    </article>
  );
}
