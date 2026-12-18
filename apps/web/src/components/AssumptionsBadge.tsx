"use client";

import Link from "next/link";
import { useId, useState } from "react";
import type { components } from "@/lib/api/schema";
import styles from "./AssumptionsBadge.module.css";

type ModelInfo = components["schemas"]["ModelInfo"];

/** ⓘ next to a result: the model behind it, its assumptions and its notices. */
export function AssumptionsBadge({ model, notices = [] }: { model: ModelInfo; notices?: ModelInfo["notices"] }) {
  const [open, setOpen] = useState(false);
  const id = useId();
  const all = [...model.notices, ...notices];
  return (
    <span className={styles.wrap}>
      <button
        type="button"
        className={styles.badge}
        aria-expanded={open}
        aria-controls={id}
        onClick={() => setOpen(!open)}
      >
        ⓘ Model
      </button>
      {open && (
        <div id={id} className={styles.popover} role="dialog" aria-label="Model and assumptions">
          <p className={styles.dynamics}>
            {model.dynamics} · {model.central_body.name}, μ = {model.central_body.mu_m3s2.toExponential(9)} m³/s²
          </p>
          <ul className={styles.list}>
            {model.assumptions.map((a) => (
              <li key={a}>{a}</li>
            ))}
          </ul>
          {all.length > 0 && (
            <ul className={styles.notices}>
              {all.map((n) => (
                <li key={n.code + n.message} data-severity={n.severity}>
                  <span aria-hidden="true">{n.severity === "warning" ? "▲" : "●"}</span> {n.message}
                </li>
              ))}
            </ul>
          )}
          <p className={styles.frame}>{model.frame}</p>
          <Link href="/model" className={styles.link}>
            Full model card →
          </Link>
        </div>
      )}
    </span>
  );
}
