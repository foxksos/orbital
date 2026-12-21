"use client";

import Link from "next/link";
import { type FormEvent, useState } from "react";
import { formatDuration } from "@/charts/scales";
import dataStyles from "@/data/Data.module.css";
import { formatWhen } from "@/data/format";
import { formatDeltaV } from "@/sim/format";
import { type TransferAsk, transferFigure, useTransfer } from "./api";
import styles from "./Analysis.module.css";
import { arcText, TransferChart } from "./TransferChart";

/** A positive number typed in a field, or null for an empty one (undefined: not a number). */
function optionalNumber(text: string): number | null | undefined {
  if (!text.trim()) return null;
  const value = Number(text);
  return Number.isFinite(value) && value > 0 ? value : undefined;
}

/** "2026-12-21T10:00" from a datetime-local field, read as UTC. */
export function utcFromLocalField(text: string): string | null {
  if (!text.trim()) return null;
  const ms = Date.parse(`${text}${text.length === 16 ? ":00" : ""}Z`);
  return Number.isFinite(ms) ? new Date(ms).toISOString() : null;
}

/** Δv to reach another catalog satellite, by Lambert's problem over a range of flight times. */
export function Transfer({ norad, onAsk }: { norad: number; onAsk?: (ask: TransferAsk) => void }) {
  const [draft, setDraft] = useState({ to: "", depart: "", tofMin: "", tofMax: "" });
  const [ask, setAsk] = useState<TransferAsk | null>(null);
  const [invalid, setInvalid] = useState<string | null>(null);
  const transfer = useTransfer(norad, ask);

  const submit = (event: FormEvent) => {
    event.preventDefault();
    const to = Number(draft.to);
    if (!Number.isInteger(to) || to < 1) return setInvalid("The target is a NORAD catalog number.");
    if (to === norad) return setInvalid("Choose another satellite to transfer to.");
    const typed = utcFromLocalField(draft.depart);
    if (draft.depart.trim() && typed === null) return setInvalid("The departure is a date and time (UTC).");
    // "Now" is the moment of asking: Compute again later asks again, and a refetch cannot
    // quietly move the departure.
    const departIso = typed ?? new Date().toISOString();
    const tofMinMin = optionalNumber(draft.tofMin);
    const tofMaxMin = optionalNumber(draft.tofMax);
    if (tofMinMin === undefined || tofMaxMin === undefined) return setInvalid("Flight times are minutes, more than zero.");
    if (tofMinMin !== null && tofMaxMin !== null && tofMaxMin <= tofMinMin) {
      return setInvalid("The longest flight must be longer than the shortest.");
    }
    setInvalid(null);
    const next = { to, departIso, tofMinMin, tofMaxMin };
    setAsk(next);
    onAsk?.(next);
  };

  const data = transfer.data;
  const best = data?.best ?? null;
  return (
    <section aria-labelledby="transfer-heading">
      <h2 className={dataStyles.heading} id="transfer-heading">
        Transfer to another satellite (Lambert)
      </h2>
      <form className={styles.stationForm} onSubmit={submit} aria-label="Transfer">
        <label>
          To NORAD
          <input inputMode="numeric" value={draft.to} placeholder="48274" onChange={(e) => setDraft({ ...draft, to: e.target.value })} />
        </label>
        <label>
          Leave (UTC)
          <input
            type="datetime-local"
            className={styles.wide}
            value={draft.depart}
            onChange={(e) => setDraft({ ...draft, depart: e.target.value })}
          />
        </label>
        <label>
          Flight from min
          <input inputMode="decimal" value={draft.tofMin} placeholder="auto" onChange={(e) => setDraft({ ...draft, tofMin: e.target.value })} />
        </label>
        <label>
          to min
          <input inputMode="decimal" value={draft.tofMax} placeholder="auto" onChange={(e) => setDraft({ ...draft, tofMax: e.target.value })} />
        </label>
        <button type="submit" className={styles.primary}>
          Compute
        </button>
      </form>
      <p className={styles.note}>
        Left empty: leave now, and fly from a tenth of the faster orbit&apos;s period to two turns of the slower one. Find a
        target&apos;s number on the <Link href="/data">Data</Link> page.
      </p>
      {invalid && <p role="alert">{invalid}</p>}
      {transfer.isError && <p role="alert">{transfer.error.message}</p>}
      {data && (
        <>
          <p className={styles.note} aria-live="polite" data-testid="transfer-best">
            {best
              ? `To ${data.to_element_set.object_name}: least Δv ${formatDeltaV(best.delta_v_ms)} (${formatDeltaV(best.delta_v1_ms)} leaving, ${formatDeltaV(best.delta_v2_ms)} arriving), arriving after ${formatDuration(best.tof_s)} at ${formatWhen(best.arrival)}, ${arcText(best)}, lowest point ${Math.round(best.min_altitude_km).toLocaleString("en-US")} km.`
              : data.points.length === 0
                ? `To ${data.to_element_set.object_name}: no arc for any of the ${data.failed} flight times (the positions line up through the Earth's centre, or SGP4 cannot place the target).`
                : `To ${data.to_element_set.object_name}: no arc in this window stays above the atmosphere.`}
          </p>
          {data.points.length > 1 && ask && (
            <TransferChart points={data.points} best={best} busy={transfer.isFetching} figure={transferFigure(norad, ask)} />
          )}
          <ul className={styles.note}>
            {data.notes.map((n) => (
              <li key={n}>{n}</li>
            ))}
          </ul>
        </>
      )}
    </section>
  );
}
