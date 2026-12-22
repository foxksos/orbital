"use client";

import Link from "next/link";
import { type FormEvent, useState } from "react";
import { formatAge, formatNumber, formatWhen } from "@/data/format";
import dataStyles from "@/data/Data.module.css";
import {
  formatAzimuth,
  formatLatLon,
  formatSeconds,
  type PassesResponse,
  passesFigure,
  type Station,
  type TransferAsk,
  trackFigure,
  usePasses,
  useSatelliteState,
  useTrack,
  useTransfer,
} from "./api";
import { ReportForm } from "@/reports/ReportForm";
import type { ReportSpec } from "@/reports/api";
import { Drift } from "./Drift";
import { GroundTrackMap } from "./GroundTrackMap";
import { HeightChart } from "./HeightChart";
import { PassesChart } from "./PassesChart";
import { Transfer } from "./Transfer";
import styles from "./Analysis.module.css";

const STATION_KEY = "orbital.groundStation";
/** Element sets older than this make a prediction doubtful (SGP4 drifts km a day). */
const STALE_DAYS = 3;

/** The station saved in this browser, if any (it never leaves the machine but for the local API). */
function savedStation(): Station | null {
  try {
    const value = JSON.parse(window.localStorage.getItem(STATION_KEY) ?? "null") as Station | null;
    return value && Number.isFinite(value.lat) && Number.isFinite(value.lon) ? value : null;
  } catch {
    return null;
  }
}

function PassesTable({ data }: { data: PassesResponse }) {
  if (data.passes.length === 0) {
    return (
      <p data-testid="no-passes">
        No passes above {data.min_elevation_deg}° in the next {data.days} days.
      </p>
    );
  }
  return (
    <div className={styles.tableWrap}>
      <table className={styles.table} data-testid="passes-table">
        <thead>
          <tr>
            <th>Rise (UTC)</th>
            <th>From</th>
            <th>Highest</th>
            <th>At (UTC)</th>
            <th>Toward</th>
            <th>Set (UTC)</th>
            <th>To</th>
            <th>Duration</th>
            <th>Range at highest</th>
            <th title="Age of the element set at the highest point">Data age</th>
          </tr>
        </thead>
        <tbody>
          {data.passes.map((p) => (
            <tr key={p.culmination}>
              <td>{p.rise ? formatWhen(p.rise) : "already up"}</td>
              <td>{formatAzimuth(p.rise_azimuth_deg)}</td>
              <td>{p.max_elevation_deg.toFixed(1)}°</td>
              <td>{formatWhen(p.culmination).slice(11)}</td>
              <td>{formatAzimuth(p.culmination_azimuth_deg)}</td>
              <td>{p.set ? formatWhen(p.set).slice(11) : "still up"}</td>
              <td>{formatAzimuth(p.set_azimuth_deg)}</td>
              <td>{formatSeconds(p.duration_s)}</td>
              <td>{formatNumber(p.range_at_culmination_km)} km</td>
              <td data-stale={p.age_days > STALE_DAYS || undefined}>{formatAge(p.age_days)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

interface PassSettings {
  days: number;
  minElevation: number;
}

function Passes({
  norad,
  station,
  onStation,
  settings: { days, minElevation },
  onSettings,
}: {
  norad: number;
  station: Station | null;
  onStation: (s: Station) => void;
  settings: PassSettings;
  onSettings: (s: PassSettings) => void;
}) {
  const [draft, setDraft] = useState({
    lat: station ? String(station.lat) : "",
    lon: station ? String(station.lon) : "",
    height: station ? String(station.heightM) : "0",
  });
  const [invalid, setInvalid] = useState<string | null>(null);
  const passes = usePasses(norad, station, days, minElevation);

  const submit = (event: FormEvent) => {
    event.preventDefault();
    const lat = Number(draft.lat);
    const lon = Number(draft.lon);
    const heightM = Number(draft.height || 0);
    if (!draft.lat.trim() || !Number.isFinite(lat) || Math.abs(lat) > 90) return setInvalid("Latitude is −90 to 90 (north positive).");
    if (!draft.lon.trim() || !Number.isFinite(lon) || Math.abs(lon) > 180) return setInvalid("Longitude is −180 to 180 (east positive).");
    if (!Number.isFinite(heightM) || heightM < -500 || heightM > 9000) return setInvalid("Height is −500 to 9,000 m.");
    setInvalid(null);
    const next = { lat, lon, heightM };
    window.localStorage.setItem(STATION_KEY, JSON.stringify(next));
    onStation(next);
  };

  return (
    <section aria-labelledby="passes-heading">
      <h2 className={dataStyles.heading} id="passes-heading">
        Passes over a ground station
      </h2>
      <form className={styles.stationForm} onSubmit={submit} aria-label="Ground station">
        <label>
          Latitude °
          <input inputMode="decimal" value={draft.lat} placeholder="51.4779" onChange={(e) => setDraft({ ...draft, lat: e.target.value })} />
        </label>
        <label>
          Longitude °
          <input inputMode="decimal" value={draft.lon} placeholder="-0.0015" onChange={(e) => setDraft({ ...draft, lon: e.target.value })} />
        </label>
        <label>
          Height m
          <input inputMode="decimal" value={draft.height} onChange={(e) => setDraft({ ...draft, height: e.target.value })} />
        </label>
        <label>
          Min. elevation °
          <input inputMode="decimal" value={minElevation} onChange={(e) => onSettings({ days, minElevation: Math.min(89, Math.max(0, Number(e.target.value) || 0)) })} />
        </label>
        <label>
          Days
          <input inputMode="numeric" value={days} onChange={(e) => onSettings({ minElevation, days: Math.min(10, Math.max(1, Math.round(Number(e.target.value) || 1))) })} />
        </label>
        <button type="submit" className={styles.primary}>
          Find passes
        </button>
      </form>
      <p className={styles.note}>
        The station is kept in this browser only. East and north are positive; the height is above the WGS-84 ellipsoid.
      </p>
      {invalid && <p role="alert">{invalid}</p>}
      {!station && <p>Enter a ground station to list the passes over it.</p>}
      {passes.isError && <p role="alert">{passes.error.message}</p>}
      {passes.data && (
        <>
          <p className={styles.note} aria-live="polite">
            {passes.data.passes.length} passes above {passes.data.min_elevation_deg}° over {formatLatLon(passes.data.station.lat_deg, "lat")},{" "}
            {formatLatLon(passes.data.station.lon_deg, "lon")} in the next {passes.data.days} days.
          </p>
          {passes.data.passes.length > 0 && (
            <PassesChart data={passes.data} figure={passesFigure(norad, passes.data)} busy={passes.isFetching} />
          )}
          <PassesTable data={passes.data} />
          <ul className={styles.note}>
            {passes.data.notes.map((n) => (
              <li key={n}>{n}</li>
            ))}
          </ul>
        </>
      )}
    </section>
  );
}

/** /satellites/[norad]: one catalog satellite, propagated with SGP4. */
export default function SatelliteView({ norad }: { norad: number }) {
  const valid = Number.isInteger(norad) && norad > 0;
  const state = useSatelliteState(valid ? norad : 1);
  // The track's window is fixed for the visit: the last orbit and the next two.
  const [opened] = useState(() => Date.now());
  const [station, setStation] = useState<Station | null>(() => savedStation());
  const [passSettings, setPassSettings] = useState<PassSettings>({ days: 2, minElevation: 10 });
  const [asked, setAsked] = useState<TransferAsk | null>(null);
  // The Transfer section's own query: a report takes a transfer only once it has an answer.
  const swept = useTransfer(norad, asked);
  const transfer = swept.data && !swept.isPlaceholderData ? asked : null;
  const period = state.data?.element_set.period_min ?? null;
  const startIso = period ? new Date(opened - period * 60_000).toISOString() : null;
  const minutes = period ? Math.min(3 * period, 4320) : 0;
  const stepS = period ? Math.min(120, Math.max(20, (period * 60) / 180)) : 30;
  const track = useTrack(norad, valid ? startIso : null, minutes, stepS);

  if (!valid) return <p role="alert">“{String(norad)}” is not a NORAD catalog number.</p>;
  if (state.isError) {
    return (
      <article className={dataStyles.page}>
        <p>
          <Link href="/data" className={styles.back}>
            ← Data
          </Link>
        </p>
        <h1 className={dataStyles.title}>NORAD {norad}</h1>
        <p role="alert">{state.error.message}</p>
      </article>
    );
  }
  if (!state.data) return <p className={dataStyles.page}>Computing the position…</p>;

  const s = state.data;
  const es = s.element_set;
  // The report asks what the page asked: its station and pass settings, its transfer.
  const report = (): ReportSpec => ({
    kind: "satellite",
    norad_id: norad,
    station: station
      ? {
          lat_deg: station.lat,
          lon_deg: station.lon,
          height_m: station.heightM,
          days: passSettings.days,
          min_elevation_deg: passSettings.minElevation,
        }
      : undefined,
    transfer: transfer
      ? {
          to: transfer.to,
          depart: transfer.departIso,
          tof_min_s: transfer.tofMinMin !== null ? transfer.tofMinMin * 60 : undefined,
          tof_max_s: transfer.tofMaxMin !== null ? transfer.tofMaxMin * 60 : undefined,
        }
      : undefined,
  });
  const contents =
    "this satellite's position, ground track and J2 drift" +
    (station ? ", its passes over your station (whose coordinates it will show)" : "") +
    (transfer ? `, the transfer to NORAD ${transfer.to}` : "");
  return (
    <article className={dataStyles.page}>
      <header className={styles.header}>
        <Link href="/data" className={styles.back}>
          ← Data
        </Link>
        <h1 className={dataStyles.title}>{es.object_name}</h1>
        <p className={dataStyles.meta} data-testid="element-set">
          NORAD {es.norad_id} · {es.object_id ?? "no COSPAR id"} · {es.regime ?? "regime unknown"} · element set of {formatWhen(es.epoch)} from
          snapshot {es.snapshot.id} of {es.snapshot.group} (download #{es.snapshot.fetch_id})
        </p>
        <p className={dataStyles.meta}>
          <Link href={`/?sats=${es.norad_id}`}>Show in the 3D view</Link>
        </p>
      </header>

      <h2 className={dataStyles.heading}>Now</h2>
      <dl className={styles.facts} data-testid="position">
        <div>
          <dt>Time (UTC)</dt>
          <dd>{formatWhen(s.at).slice(11, 19)}</dd>
        </div>
        <div>
          <dt>Latitude</dt>
          <dd>{formatLatLon(s.ground.lat_deg, "lat")}</dd>
        </div>
        <div>
          <dt>Longitude</dt>
          <dd>{formatLatLon(s.ground.lon_deg, "lon")}</dd>
        </div>
        <div>
          <dt>Height</dt>
          <dd>{formatNumber(s.ground.height_km, 1)} km</dd>
        </div>
        <div>
          <dt>Speed</dt>
          <dd>{s.speed_km_s.toFixed(3)} km/s</dd>
        </div>
        <div>
          <dt>Element set age</dt>
          <dd data-stale={s.age_days > STALE_DAYS || undefined}>{formatAge(s.age_days)}</dd>
        </div>
      </dl>
      <p className={styles.note}>
        A prediction, updated every 10 seconds. {s.model.accuracy}
        {s.age_days > STALE_DAYS && " This element set is old: download the group again for a better prediction."}
      </p>

      {track.isError && <p role="alert">{track.error.message}</p>}
      {track.data && startIso && (
        <>
          <GroundTrackMap
            points={track.data.points}
            nowIso={s.at}
            current={s.ground}
            station={station}
            objectName={es.object_name}
            busy={track.isFetching}
            figure={trackFigure(norad, startIso, minutes, stepS, "map", s.at, station)}
          />
          <HeightChart
            points={track.data.points}
            nowIso={s.at}
            objectName={es.object_name}
            busy={track.isFetching}
            figure={trackFigure(norad, startIso, minutes, stepS, "height", s.at)}
          />
        </>
      )}

      <Passes norad={norad} station={station} onStation={setStation} settings={passSettings} onSettings={setPassSettings} />

      <Drift norad={norad} />

      <Transfer norad={norad} onAsk={setAsked} />

      <ReportForm spec={report} contents={contents} />

      <h2 className={dataStyles.heading}>Model</h2>
      <ul className={styles.note} data-testid="model">
        <li>{s.model.propagator}</li>
        <li>{s.model.frames}</li>
        <li>Earth orientation: {s.model.earth_orientation}</li>
      </ul>
    </article>
  );
}
