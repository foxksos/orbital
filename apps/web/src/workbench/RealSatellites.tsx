"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { type FormEvent, useDeferredValue, useEffect, useState } from "react";
import { formatLatLon } from "@/analysis/api";
import { type GroupStatus, useGroups } from "@/data/catalogApi";
import { formatAge, formatNumber, formatWhen } from "@/data/format";
import { createApiClient } from "@/lib/api/client";
import { temeToGeodetic } from "@/physics/teme";
import { formatPeriod } from "@/sim/format";
import { liveReal, type RealLiveState } from "@/sim/live";
import {
  MAX_REAL_SATELLITES,
  type RealSatelliteEntry,
  realId,
  useRealSatelliteData,
  useRealSatellites,
  useSimTimeMs,
} from "@/sim/real";
import { useView } from "@/sim/view";
import { color } from "@/styles/tokens";
import styles from "./ScenarioPanel.module.css";

const LIVE_REFRESH_MS = 200;
/** Element sets older than this make a prediction doubtful (as on the satellite pages). */
const STALE_DAYS = 3;

/** The group to search: the downloaded one with the most objects (usually "active"). */
function searchGroup(groups: GroupStatus[] | undefined): GroupStatus | null {
  let best: GroupStatus | null = null;
  for (const g of groups ?? []) {
    if (g.snapshot && (!best || g.snapshot.objects > best.snapshot!.objects)) best = g;
  }
  return best;
}

function useCatalogSearch(text: string) {
  const q = text.trim();
  const wanted = q.length >= 2 && !/^\d+$/.test(q);
  const groups = useGroups(q.length > 0);
  const group = searchGroup(groups.data?.groups);
  const search = useQuery({
    queryKey: ["catalog", "search", group?.name, q],
    enabled: wanted && group !== null,
    queryFn: async () => {
      const { data } = await createApiClient().GET("/v1/data/satellites", {
        params: { query: { group: group!.name, q, limit: 8 } },
      });
      if (!data) throw new Error("The catalog could not be searched.");
      return data.satellites;
    },
  });
  return { group, noCatalog: groups.isSuccess && group === null, wanted, ...search };
}

/** A real satellite's interpolated state, re-read a few times a second. */
function useLiveReal(norad: number): RealLiveState | null | undefined {
  const [state, setState] = useState<RealLiveState | null | undefined>(undefined);
  useEffect(() => {
    const timer = window.setInterval(() => setState(liveReal.get(norad)), LIVE_REFRESH_MS);
    return () => window.clearInterval(timer);
  }, [norad]);
  return state;
}

function ageText(days: number): string {
  return days >= 0 ? `${formatAge(days)} old` : `epoch ${formatAge(days)}`;
}

/** The list of shown satellites and the box to add more. */
export function RealSatellites() {
  const reals = useRealSatelliteData();
  const add = useRealSatellites((s) => s.add);
  const remove = useRealSatellites((s) => s.remove);
  const { selectedSatelliteId, select } = useView();
  const nowMs = useSimTimeMs(1_000);
  const [text, setText] = useState("");
  const search = useCatalogSearch(useDeferredValue(text));
  const full = reals.length >= MAX_REAL_SATELLITES;
  const typed = text.trim();
  const typedNorad = /^\d{1,9}$/.test(typed) && Number(typed) > 0 ? Number(typed) : null;

  const show = (norad: number) => {
    if (add(norad) || reals.some((r) => r.norad === norad)) select(realId(norad));
    setText("");
  };
  const submit = (event: FormEvent) => {
    event.preventDefault();
    const first = search.data?.[0];
    if (typedNorad !== null) show(typedNorad);
    else if (first) show(first.norad_id);
  };

  return (
    <section aria-labelledby="real-satellites-heading">
      <h2 className={styles.heading} id="real-satellites-heading">
        Real satellites (SGP4)
      </h2>
      {reals.length === 0 ? (
        <p className={styles.hint}>
          Catalog satellites where SGP4 puts them, from their latest element sets. Find one by name or NORAD number.
        </p>
      ) : (
        <ul className={styles.reals} aria-label="Real satellites">
          {reals.map(({ norad, data, error, pending }) => {
            const name = data?.elementSet.object_name ?? `NORAD ${norad}`;
            const days = data ? (nowMs - data.epochMs) / 86_400_000 : 0;
            return (
              <li key={norad} className={styles.real}>
                <span className={styles.dot} style={{ background: color.seriesNeutral }} aria-hidden="true" />
                <button
                  type="button"
                  className={styles.realName}
                  aria-pressed={selectedSatelliteId === realId(norad)}
                  onClick={() => select(realId(norad))}
                >
                  <span className={styles.name}>{name}</span>
                  <span className={error ? styles.problem : styles.description} data-stale={days > STALE_DAYS || undefined}>
                    {error ? error.message : pending ? "Computing positions…" : `${norad} · elements ${ageText(days)}`}
                  </span>
                </button>
                <button
                  type="button"
                  className={styles.remove}
                  aria-label={`Remove ${name}`}
                  onClick={() => {
                    remove(norad);
                    if (selectedSatelliteId === realId(norad)) select(null);
                  }}
                >
                  ×
                </button>
              </li>
            );
          })}
        </ul>
      )}
      <form className={styles.find} role="search" aria-label="Add a real satellite" onSubmit={submit}>
        <input
          type="search"
          className={styles.input}
          aria-label="Find a catalog satellite"
          placeholder={full ? `At most ${MAX_REAL_SATELLITES} at once` : "Name or NORAD number"}
          value={text}
          disabled={full}
          onChange={(event) => setText(event.target.value)}
        />
      </form>
      {typed && !full && (
        <ul className={styles.matches} aria-label="Matches">
          {typedNorad !== null && (
            <li>
              <button type="button" onClick={() => show(typedNorad)}>
                Show NORAD {typedNorad}
              </button>
            </li>
          )}
          {search.data?.map((sat) => (
            <li key={sat.norad_id}>
              <button type="button" onClick={() => show(sat.norad_id)}>
                {sat.object_name}
                <span className={styles.description}>
                  {sat.norad_id} · {sat.regime ?? "regime unknown"}
                </span>
              </button>
            </li>
          ))}
          {search.wanted && search.isSuccess && search.data.length === 0 && (
            <li className={styles.hint}>Nothing in {search.group?.title} matches.</li>
          )}
          {search.wanted && search.noCatalog && (
            <li className={styles.hint}>
              No catalog yet: download a group on the <Link href="/data">Data page</Link>.
            </li>
          )}
          {search.isError && <li className={styles.problem}>{search.error.message}</li>}
        </ul>
      )}
    </section>
  );
}

/** Readouts for the selected real satellite, in the satellite pages' formats. */
export function RealReadouts({ entry }: { entry: RealSatelliteEntry }) {
  const live = useLiveReal(entry.norad);
  const { data } = entry;
  if (!data) {
    return entry.error ? (
      <p className={styles.error}>{entry.error.message}</p>
    ) : (
      <p className={styles.notice}>Computing positions…</p>
    );
  }
  const ground = live ? temeToGeodetic(live.r_km, live.utcMs) : null;
  const es = data.elementSet;
  const days = live ? (live.utcMs - data.epochMs) / 86_400_000 : null;
  const dash = live === undefined ? "…" : "–";
  return (
    <>
      <dl className={styles.readouts} data-testid="real-readouts">
        <div>
          <dt>Latitude</dt>
          <dd data-testid="real-latitude">{ground ? formatLatLon(ground.latDeg, "lat") : dash}</dd>
        </div>
        <div>
          <dt>Longitude</dt>
          <dd data-testid="real-longitude">{ground ? formatLatLon(ground.lonDeg, "lon") : dash}</dd>
        </div>
        <div>
          <dt>Height</dt>
          <dd data-testid="real-height">{ground ? `${formatNumber(ground.heightKm, 1)} km` : dash}</dd>
        </div>
        <div>
          <dt>Speed</dt>
          <dd>{live ? `${Math.hypot(...live.v_km_s).toFixed(3)} km/s` : dash}</dd>
        </div>
        <div>
          <dt>Period</dt>
          <dd>{es.period_min ? formatPeriod(es.period_min * 60) : "–"}</dd>
        </div>
        <div>
          <dt>Perigee</dt>
          <dd>{es.perigee_km !== null ? `${formatNumber(es.perigee_km)} km` : "–"}</dd>
        </div>
        <div>
          <dt>Apogee</dt>
          <dd>{es.apogee_km !== null ? `${formatNumber(es.apogee_km)} km` : "–"}</dd>
        </div>
        <div>
          <dt>Element set age</dt>
          <dd data-stale={(days ?? 0) > STALE_DAYS || undefined}>{days !== null ? formatAge(days) : dash}</dd>
        </div>
      </dl>
      {live === null && (
        <p className={styles.notice}>No position at this time: SGP4 cannot reach it, or it is outside the window.</p>
      )}
      <p className={styles.notice} data-testid="real-source">
        NORAD {es.norad_id}: element set of {formatWhen(es.epoch)} from snapshot {es.snapshot.id} of {es.snapshot.group}{" "}
        (download #{es.snapshot.fetch_id}). Interpolated within {formatNumber(data.interpolationErrorM, 1)} m of SGP4.{" "}
        {data.accuracy}
      </p>
      <p className={styles.notice}>
        <Link href={`/satellites/${es.norad_id}`}>Satellite page: ground track and passes</Link>
      </p>
    </>
  );
}
