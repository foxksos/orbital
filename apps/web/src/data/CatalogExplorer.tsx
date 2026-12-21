"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { useDebounced } from "@/lib/useDebounced";
import {
  type CatalogFilters,
  type CatalogView,
  exportHref,
  type GroupStatus,
  NO_FILTERS,
  type Regime,
  REGIMES,
  type Satellite,
  type SortKey,
  useGroups,
  useRefresh,
  useSatellites,
  useTracking,
} from "./catalogApi";
import { formatAge, formatNumber, formatWhen } from "./format";
import styles from "./Catalog.module.css";
import { Population } from "./Population";

const PAGE = 50;
/** Element sets older than this are flagged: SGP4 errors grow by kilometres a day. */
const STALE_DAYS = 14;

/** The current time, updated every `ms` (render stays pure). */
function useNow(ms: number): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), ms);
    return () => window.clearInterval(timer);
  }, [ms]);
  return now;
}

function defaultGroup(groups: GroupStatus[]): string {
  const downloaded = groups
    .filter((g) => g.snapshot)
    .sort((a, b) => Date.parse(b.snapshot!.downloaded_at) - Date.parse(a.snapshot!.downloaded_at));
  return downloaded[0]?.name ?? "active";
}

const COLUMNS: { key: SortKey | null; label: string; numeric?: boolean; title?: string }[] = [
  { key: "name", label: "Name" },
  { key: "norad_id", label: "NORAD", numeric: true },
  { key: null, label: "COSPAR" },
  { key: "regime", label: "Regime" },
  { key: "perigee", label: "Perigee km", numeric: true, title: "Mean perigee height" },
  { key: "apogee", label: "Apogee km", numeric: true, title: "Mean apogee height" },
  { key: "inclination", label: "Incl. °", numeric: true },
  { key: "period", label: "Period min", numeric: true },
  { key: "epoch", label: "Data age", numeric: true, title: "Time since the element set's epoch (\"in …\": an epoch ahead, a prediction)" },
];

function Row({ s }: { s: Satellite }) {
  return (
    <tr>
      <td>
        <Link href={`/satellites/${s.norad_id}`}>{s.object_name}</Link>
      </td>
      <td className={styles.num}>{s.norad_id}</td>
      <td className={styles.mono}>{s.object_id ?? "–"}</td>
      <td>{s.regime ?? "Unknown"}</td>
      <td className={styles.num}>{formatNumber(s.perigee_km)}</td>
      <td className={styles.num}>{formatNumber(s.apogee_km)}</td>
      <td className={styles.num}>{formatNumber(s.inclination_deg, 2)}</td>
      <td className={styles.num}>{formatNumber(s.period_min, 1)}</td>
      <td className={styles.num} data-stale={s.epoch_age_days > STALE_DAYS || undefined}>
        {formatAge(s.epoch_age_days)}
      </td>
    </tr>
  );
}

function Provenance({ snapshot }: { snapshot: NonNullable<GroupStatus["snapshot"]> }) {
  return (
    <p className={styles.meta} data-testid="snapshot-provenance">
      {formatNumber(snapshot.objects)} objects, downloaded {formatWhen(snapshot.downloaded_at)} from CelesTrak
      (download #{snapshot.fetch_id} in the log below, SHA-256 <span className={styles.mono}>{snapshot.sha256.slice(0, 12)}</span>).
      {snapshot.epoch_min && snapshot.epoch_max && (
        <> Element sets from {formatWhen(snapshot.epoch_min)} to {formatWhen(snapshot.epoch_max)}.</>
      )}
    </p>
  );
}

function GroupControls({ group, autoRefresh }: { group: GroupStatus; autoRefresh: boolean }) {
  const refresh = useRefresh();
  const tracking = useTracking();
  const now = useNow(30_000);
  const nextAt = group.next_download_at ? Date.parse(group.next_download_at) : null;
  const waiting = nextAt !== null && nextAt > now;
  return (
    <div className={styles.controls}>
      <div className={styles.actions}>
        <button
          type="button"
          className={styles.primary}
          disabled={waiting || refresh.isPending}
          onClick={() => refresh.mutate(group.name)}
        >
          {refresh.isPending ? "Downloading…" : group.snapshot ? "Download the latest" : "Download"}
        </button>
        <label className={styles.checkbox}>
          <input
            type="checkbox"
            checked={group.tracked}
            disabled={tracking.isPending}
            onChange={(e) => tracking.mutate({ group: group.name, tracked: e.target.checked })}
          />
          Refresh on schedule
        </label>
      </div>
      <p className={styles.meta} aria-live="polite">
        {waiting
          ? `CelesTrak's rules allow the next download after ${formatWhen(group.next_download_at!)} (one per 2-hour update).`
          : "CelesTrak publishes new data every 2 hours; ORBITAL downloads a group at most once per update."}{" "}
        {group.tracked &&
          (autoRefresh
            ? "This group is refreshed on schedule while ORBITAL runs."
            : "Automatic refresh is off here (ORBITAL_AUTO_REFRESH=0): run `orbital data refresh` on a schedule instead.")}
      </p>
      {refresh.isError && <p role="alert">{refresh.error.message}</p>}
      {refresh.isSuccess && <p role="status">{refresh.data.message}</p>}
      {tracking.isError && <p role="alert">{tracking.error.message}</p>}
    </div>
  );
}

function Filters({
  filters,
  counts,
  onChange,
}: {
  filters: CatalogFilters;
  counts: Record<string, number>;
  onChange: (f: CatalogFilters) => void;
}) {
  const set = <K extends keyof CatalogFilters>(key: K, value: CatalogFilters[K]) => onChange({ ...filters, [key]: value });
  const numberInput = (key: keyof CatalogFilters, label: string, placeholder: string) => (
    <label>
      {label}
      <input inputMode="decimal" size={7} placeholder={placeholder} value={filters[key]} onChange={(e) => set(key, e.target.value)} />
    </label>
  );
  return (
    <form className={styles.filters} role="search" aria-label="Filter the catalog" onSubmit={(e) => e.preventDefault()}>
      <label className={styles.search}>
        Name, NORAD or COSPAR id
        <input type="search" value={filters.q} onChange={(e) => set("q", e.target.value)} placeholder="ISS, 25544, 1998-067A" />
      </label>
      <label>
        Regime
        <select value={filters.regime} onChange={(e) => set("regime", e.target.value as Regime)}>
          <option value="">All</option>
          {REGIMES.map((r) => (
            <option key={r} value={r}>
              {r} ({formatNumber(counts[r] ?? 0)})
            </option>
          ))}
        </select>
      </label>
      {numberInput("inclinationMin", "Incl. from °", "0")}
      {numberInput("inclinationMax", "to °", "180")}
      {numberInput("altitudeMin", "Perigee ≥ km", "")}
      {numberInput("altitudeMax", "Apogee ≤ km", "")}
      {numberInput("maxAgeDays", "Data age ≤ days", "")}
      <button type="button" className={styles.secondary} onClick={() => onChange(NO_FILTERS)}>
        Clear
      </button>
    </form>
  );
}

/** The satellite catalog: CelesTrak groups as dated snapshots, filtered and exported. */
export function CatalogExplorer() {
  const groups = useGroups();
  const [chosen, setChosen] = useState<string | null>(null);
  const [filters, setFilters] = useState<CatalogFilters>(NO_FILTERS);
  const [sort, setSort] = useState<{ key: SortKey; order: "asc" | "desc" }>({ key: "name", order: "asc" });
  const [show, setShow] = useState<"objects" | "population">("objects");
  const list = groups.data?.groups ?? [];
  const groupName = chosen ?? defaultGroup(list);
  const group = list.find((g) => g.name === groupName);
  const settledFilters = useDebounced(filters, 300);
  const view: CatalogView = { group: groupName, filters: settledFilters, sort: sort.key, order: sort.order };
  const viewKey = JSON.stringify(view);
  // The page belongs to a view: any change of group, filter or order starts at the top.
  const [paging, setPaging] = useState({ key: viewKey, offset: 0 });
  const offset = paging.key === viewKey ? paging.offset : 0;
  const satellites = useSatellites(view, PAGE, offset, Boolean(group?.snapshot));

  if (groups.isError) return <p role="alert">{groups.error.message}</p>;
  if (!groups.data || !group) return <p>Loading the catalog…</p>;

  const sections = [...new Set(list.map((g) => g.section))];
  const data = satellites.data;
  const toggleSort = (key: SortKey) =>
    setSort((s) => (s.key === key ? { key, order: s.order === "asc" ? "desc" : "asc" } : { key, order: "asc" }));

  return (
    <section className={styles.explorer} aria-label="Satellite catalog">
      <div className={styles.toolbar}>
        <label className={styles.groupPicker}>
          CelesTrak group
          <select value={groupName} onChange={(e) => setChosen(e.target.value)}>
            {sections.map((section) => (
              <optgroup key={section} label={section}>
                {list
                  .filter((g) => g.section === section)
                  .map((g) => (
                    <option key={g.name} value={g.name}>
                      {g.title}
                      {g.snapshot ? ` (${formatNumber(g.snapshot.objects)})` : ""}
                      {g.tracked ? " · scheduled" : ""}
                    </option>
                  ))}
              </optgroup>
            ))}
          </select>
        </label>
        {data && data.total > 0 && (
          <a className={styles.secondary} href={exportHref(view)} download>
            Export CSV
          </a>
        )}
      </div>
      <GroupControls group={group} autoRefresh={groups.data.auto_refresh} />

      {!group.snapshot ? (
        <p data-testid="no-snapshot">
          No snapshot of {group.title} yet. Download it to browse its satellites; every row will name the download it
          came from.
        </p>
      ) : (
        <>
          <Provenance snapshot={group.snapshot} />
          <Filters filters={filters} counts={data?.regimes ?? {}} onChange={setFilters} />
          <div className={styles.viewBar}>
            <span className={styles.views} role="group" aria-label="Show">
              <button type="button" aria-pressed={show === "objects"} onClick={() => setShow("objects")}>
                Objects
              </button>
              <button type="button" aria-pressed={show === "population"} onClick={() => setShow("population")}>
                Population
              </button>
            </span>
            {show === "objects" && data && (
              <p className={styles.meta} aria-live="polite" data-testid="catalog-count">
                {data.total === 0
                  ? "No objects match these filters."
                  : `${formatNumber(offset + 1)}–${formatNumber(offset + data.satellites.length)} of ${formatNumber(data.total)} objects`}
              </p>
            )}
          </div>
          {show === "population" && <Population view={view} enabled />}
          {show === "objects" && satellites.isError && <p role="alert">{satellites.error.message}</p>}
          {show === "objects" && data && (
            <>
              <div className={styles.tableWrap}>
                <table className={styles.table} data-testid="catalog-table">
                  <thead>
                    <tr>
                      {COLUMNS.map((c) => (
                        <th
                          key={c.label}
                          className={c.numeric ? styles.num : undefined}
                          title={c.title}
                          aria-sort={c.key && sort.key === c.key ? (sort.order === "asc" ? "ascending" : "descending") : undefined}
                        >
                          {c.key ? (
                            <button type="button" className={styles.sortButton} onClick={() => toggleSort(c.key!)}>
                              {c.label}
                              {sort.key === c.key ? (sort.order === "asc" ? " ↑" : " ↓") : ""}
                            </button>
                          ) : (
                            c.label
                          )}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {data.satellites.map((s) => (
                      <Row key={s.norad_id} s={s} />
                    ))}
                  </tbody>
                </table>
              </div>
              <div className={styles.actions}>
                <button
                  type="button"
                  className={styles.secondary}
                  disabled={offset === 0}
                  onClick={() => setPaging({ key: viewKey, offset: Math.max(0, offset - PAGE) })}
                >
                  Previous
                </button>
                <button
                  type="button"
                  className={styles.secondary}
                  disabled={offset + PAGE >= data.total}
                  onClick={() => setPaging({ key: viewKey, offset: offset + PAGE })}
                >
                  Next
                </button>
              </div>
              <p className={styles.meta}>
                {data.model} Data older than {STALE_DAYS} days is marked.
              </p>
            </>
          )}
        </>
      )}
    </section>
  );
}
