"use client";

import { useQuery } from "@tanstack/react-query";
import { createApiClient } from "@/lib/api/client";
import styles from "./ModelCardView.module.css";

/** GET /v1/model-card, rendered: what ORBITAL models and where it stops being valid. */
export function ModelCardView() {
  const card = useQuery({
    queryKey: ["model-card"],
    staleTime: Infinity,
    queryFn: async () => {
      const { data } = await createApiClient().GET("/v1/model-card");
      if (!data) throw new Error("model card unavailable");
      return data;
    },
  });
  if (card.isError) return <p className={styles.page}>The model card needs the ORBITAL API, which is unreachable.</p>;
  if (!card.data) return <p className={styles.page}>Loading the model card…</p>;
  const { disclaimer, frame, constants, features, validity_limits: limits, version } = card.data;
  return (
    <article className={styles.page}>
      <h1 className={styles.title}>Model card</h1>
      <p className={styles.lead}>{disclaimer}</p>
      <p className={styles.meta}>ORBITAL API {version}. {frame}</p>

      <h2 className={styles.heading}>Constants</h2>
      <div className="scroll-x" tabIndex={0} role="group" aria-label="Constants">
        <table className={styles.table}>
          <thead><tr><th>Quantity</th><th>Symbol</th><th>Value</th><th>Source</th></tr></thead>
          <tbody>
            {constants.map((c) => (
              <tr key={c.symbol}>
                <td>{c.name}</td>
                <td>{c.symbol}</td>
                <td className={styles.num}>
                  {c.value.toPrecision(10)} {c.unit === "1" ? "(dimensionless)" : c.unit}
                </td>
                <td>{c.source}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <h2 className={styles.heading}>Features and their assumptions</h2>
      <div className={styles.features}>
        {features.map((f) => (
          <section key={f.feature} className={styles.feature}>
            <h3>{f.feature.replace(/_/g, " ")}</h3>
            <p className={styles.meta}>{f.dynamics}</p>
            <ul>{f.assumptions.map((a) => <li key={a}>{a}</li>)}</ul>
            <p className={styles.meta}>Not modeled: {f.not_modeled.join(", ")}.</p>
          </section>
        ))}
      </div>

      <h2 className={styles.heading}>Validity limits</h2>
      <div className="scroll-x" tabIndex={0} role="group" aria-label="Validity limits">
        <table className={styles.table}>
          <thead><tr><th>Code</th><th>Kind</th><th>When</th><th>Why</th></tr></thead>
          <tbody>
            {limits.map((l) => (
              <tr key={l.code}>
                <td><code>{l.code}</code></td>
                <td>{l.severity}</td>
                <td>{l.condition}</td>
                <td>{l.explanation}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </article>
  );
}
