"use client";

import { useEffect, useState } from "react";
import { useOrbitProperties } from "@/lib/api/orbits";
import type { OrbitState } from "@/physics/kepler";
import { R_EARTH_M } from "@/physics/constants";
import { useSimulation } from "@/sim/context";
import type { Preset } from "@/sim/presets";
import { formatKm, formatPeriod, formatSpeed } from "@/sim/format";
import { liveStates } from "@/sim/live";
import { noradOf, realId, useRealSatelliteData } from "@/sim/real";
import { useView } from "@/sim/view";
import { RealReadouts, RealSatellites } from "./RealSatellites";
import styles from "./ScenarioPanel.module.css";

const LIVE_REFRESH_MS = 200;

/** Read a satellite's animated state a few times a second. */
function useLiveState(satelliteId: string | null): OrbitState | null {
  const [state, setState] = useState<OrbitState | null>(null);
  useEffect(() => {
    if (!satelliteId) return;
    const tick = () => setState(liveStates.get(satelliteId) ?? null);
    tick();
    const timer = window.setInterval(tick, LIVE_REFRESH_MS);
    return () => window.clearInterval(timer);
  }, [satelliteId]);
  return satelliteId ? state : null;
}

function findSatellite(presets: Preset[], satelliteId: string | null) {
  for (const preset of presets) {
    const def = preset.satellites.find((s) => s.id === satelliteId);
    if (def) return { preset, def, orbit: preset.orbits.find((o) => o.id === def.orbitId)! };
  }
  return null;
}

export function ScenarioPanel() {
  const { presets } = useSimulation();
  const { active, selectedSatelliteId, togglePreset, select } = useView();

  const selected = findSatellite(presets, selectedSatelliteId);
  const reals = useRealSatelliteData();
  const selectedNorad = noradOf(selectedSatelliteId);
  const selectedReal = reals.find((r) => r.norad === selectedNorad) ?? null;

  const live = useLiveState(selected?.def.id ?? null);
  const properties = useOrbitProperties(selected?.orbit.elements ?? null);
  const selectable = presets.filter((p) => active.includes(p.id));

  return (
    <aside className={styles.panel} aria-label="Scenario">
      <section>
        <h2 className={styles.heading}>Illustrative orbits</h2>
        <ul className={styles.presets}>
          {presets.map((preset) => (
            <li key={preset.id}>
              <label className={styles.preset}>
                <input
                  type="checkbox"
                  checked={active.includes(preset.id)}
                  onChange={() => togglePreset(preset.id)}
                />
                <span className={styles.swatch} style={{ background: preset.color }} aria-hidden="true" />
                <span>
                  <span className={styles.name}>{preset.name}</span>
                  <span className={styles.description}>{preset.description}</span>
                </span>
              </label>
            </li>
          ))}
        </ul>
      </section>

      <RealSatellites />

      <section>
        <h2 className={styles.heading}>Selected satellite</h2>
        <select
          className={styles.select}
          aria-label="Selected satellite"
          value={selectedSatelliteId ?? ""}
          onChange={(event) => select(event.target.value || null)}
        >
          <option value="">None</option>
          {selectable.map((preset) => (
            <optgroup key={preset.id} label={preset.name}>
              {preset.satellites.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.name}
                </option>
              ))}
            </optgroup>
          ))}
          {reals.length > 0 && (
            <optgroup label="Real satellites (SGP4)">
              {reals.map(({ norad, data }) => (
                <option key={norad} value={realId(norad)}>
                  {data?.elementSet.object_name ?? `NORAD ${norad}`}
                </option>
              ))}
            </optgroup>
          )}
        </select>

        {/* Keyed: a new satellite's readouts start from its own state. */}
        {selectedReal && <RealReadouts key={selectedReal.norad} entry={selectedReal} />}

        {selected && (
          <dl className={styles.readouts} data-testid="selected-readouts">
            <div>
              <dt>Altitude</dt>
              <dd data-testid="live-altitude">{live ? formatKm(live.radius_m - R_EARTH_M) : "…"}</dd>
            </div>
            <div>
              <dt>Speed</dt>
              <dd data-testid="live-speed">{live ? formatSpeed(live.speed_ms) : "…"}</dd>
            </div>
            <div>
              <dt>Period</dt>
              <dd data-testid="orbit-period">
                {properties.data ? formatPeriod(properties.data.result.period_s) : "…"}
              </dd>
            </div>
            <div>
              <dt>Perigee</dt>
              <dd>{properties.data ? formatKm(properties.data.result.periapsis_altitude_m) : "…"}</dd>
            </div>
            <div>
              <dt>Apogee</dt>
              <dd>{properties.data ? formatKm(properties.data.result.apoapsis_altitude_m) : "…"}</dd>
            </div>
          </dl>
        )}
        {properties.isError && (
          <p className={styles.error}>Orbit properties need the ORBITAL API, which is unreachable.</p>
        )}
        {properties.data?.model.notices.map((notice) => (
          <p key={notice.code} className={styles.notice}>
            {notice.message}
          </p>
        ))}
      </section>

      <footer className={styles.model}>
        <p>
          <strong>Illustrative orbits:</strong> two-body Kepler motion around a spherical Earth
          rotating at sidereal rate (GMST). Live altitude and speed come from the animation; period
          and apsides from the API. Not live satellite positions.
        </p>
        <p>
          <strong>Real satellites:</strong> SGP4 from the catalog&apos;s element sets (about 1 km at
          their epoch, a few km more each day), computed by the API and interpolated in the browser
          to within metres. Drawn in SGP4&apos;s TEME frame, in which the Earth turns by GMST; heights
          are above the WGS-84 ellipsoid.
        </p>
      </footer>
    </aside>
  );
}
