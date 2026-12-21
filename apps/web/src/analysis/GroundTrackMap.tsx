"use client";

import { type PointerEvent, useRef, useState } from "react";
import { ChartFrame, Tooltip } from "@/charts/ChartFrame";
import { useWidth } from "@/charts/useWidth";
import chartStyles from "@/charts/Charts.module.css";
import { formatWhen } from "@/data/format";
import { formatLatLon, type GroundPoint, splitAtAntimeridian, type Station } from "./api";
import styles from "./Analysis.module.css";

const LON_TICKS = [-180, -120, -60, 0, 60, 120, 180];
const LAT_TICKS = [-60, -30, 0, 30, 60];
const M = { left: 36, right: 8, top: 8, bottom: 22 };
/** A pointer within this many pixels of the track reads the nearest point. */
const HIT_PX = 24;

function lonLabel(lon: number): string {
  return lon === 0 || Math.abs(lon) === 180 ? `${Math.abs(lon)}°` : `${Math.abs(lon)}°${lon < 0 ? "W" : "E"}`;
}

function latLabel(lat: number): string {
  return lat === 0 ? "0°" : `${Math.abs(lat)}°${lat < 0 ? "S" : "N"}`;
}

/**
 * A ground track on an equirectangular map: the last orbit faded, the next
 * ones in full, the satellite now, and a ground station if one is set. The
 * Blue Marble image is a dimmed backdrop; the track carries a dark casing so
 * it reads over land and sea alike.
 */
export function GroundTrackMap({
  points,
  nowIso,
  current,
  station,
  objectName,
  busy,
  figure,
}: {
  points: GroundPoint[];
  nowIso: string;
  current: GroundPoint | null;
  station: Station | null;
  objectName: string;
  busy: boolean;
  figure?: string;
}) {
  const box = useRef<HTMLDivElement>(null);
  const width = useWidth(box, 720);
  const plotW = width - M.left - M.right;
  const plotH = plotW / 2;
  const height = plotH + M.top + M.bottom;
  const x = (lon: number) => M.left + ((lon + 180) / 360) * plotW;
  const y = (lat: number) => M.top + ((90 - lat) / 180) * plotH;
  const [hover, setHover] = useState<number | null>(null);

  const now = Date.parse(nowIso);
  const past = points.filter((p) => Date.parse(p.time) <= now);
  const future = points.filter((p) => Date.parse(p.time) >= now);
  const path = (run: GroundPoint[]) => run.map((p, i) => `${i ? "L" : "M"}${x(p.lon_deg).toFixed(1)},${y(p.lat_deg).toFixed(1)}`).join("");
  const lines = (part: GroundPoint[]) => splitAtAntimeridian(part).map(path);

  const onMove = (event: PointerEvent<SVGSVGElement>) => {
    const rect = event.currentTarget.getBoundingClientRect();
    const px = event.clientX - rect.left;
    const py = event.clientY - rect.top;
    let best: number | null = null;
    let bestD = HIT_PX;
    points.forEach((p, i) => {
      const d = Math.hypot(x(p.lon_deg) - px, y(p.lat_deg) - py);
      if (d < bestD) {
        bestD = d;
        best = i;
      }
    });
    setHover(best);
  };
  const hovered = hover !== null ? points[hover] : undefined;
  const everyN = Math.max(1, Math.round(points.length / 60)); // the table: about 60 rows

  return (
    <ChartFrame
      title="Ground track"
      caption={`Where ${objectName} passes overhead: the last orbit (faded) and the next two, by SGP4`}
      busy={busy}
      figure={figure}
      testId="ground-track-chart"
      legend={
        <>
          <span className={chartStyles.legendItem}>
            <span className={styles.keyTrack} aria-hidden="true" />
            next two orbits
          </span>
          <span className={chartStyles.legendItem}>
            <span className={styles.keyPast} aria-hidden="true" />
            last orbit
          </span>
          <span className={chartStyles.legendItem}>
            <span className={styles.keyNow} aria-hidden="true" />
            now
          </span>
          {station && (
            <span className={chartStyles.legendItem}>
              <span className={styles.keyStation} aria-hidden="true" />
              ground station
            </span>
          )}
        </>
      }
      table={
        <table className={chartStyles.table}>
          <thead>
            <tr>
              <th>Time (UTC)</th>
              <th>Latitude</th>
              <th>Longitude</th>
              <th>Height km</th>
            </tr>
          </thead>
          <tbody>
            {points
              .filter((_, i) => i % everyN === 0)
              .map((p) => (
                <tr key={p.time}>
                  <td>{formatWhen(p.time)}</td>
                  <td>{formatLatLon(p.lat_deg, "lat")}</td>
                  <td>{formatLatLon(p.lon_deg, "lon")}</td>
                  <td>{p.height_km.toFixed(1)}</td>
                </tr>
              ))}
          </tbody>
        </table>
      }
    >
      <div className={chartStyles.plot} ref={box} data-testid="ground-track">
        <svg
          width={width}
          height={height}
          role="img"
          aria-label={`Ground track of ${objectName} on a world map`}
          onPointerMove={onMove}
          onPointerLeave={() => setHover(null)}
        >
          <image
            href="/textures/earth-blue-marble.jpg"
            x={M.left}
            y={M.top}
            width={plotW}
            height={plotH}
            preserveAspectRatio="none"
            className={styles.basemap}
          />
          {LON_TICKS.map((lon) => (
            <g key={`lon${lon}`}>
              <line x1={x(lon)} x2={x(lon)} y1={M.top} y2={M.top + plotH} className={styles.graticule} />
              <text x={x(lon)} y={height - 6} textAnchor="middle" className={chartStyles.tick}>
                {lonLabel(lon)}
              </text>
            </g>
          ))}
          {LAT_TICKS.map((lat) => (
            <g key={`lat${lat}`}>
              <line x1={M.left} x2={M.left + plotW} y1={y(lat)} y2={y(lat)} className={styles.graticule} />
              <text x={M.left - 6} y={y(lat) + 4} textAnchor="end" className={chartStyles.tick}>
                {latLabel(lat)}
              </text>
            </g>
          ))}
          {lines(past).map((d, i) => (
            <g key={`p${i}`} className={styles.past}>
              <path d={d} className={styles.casing} />
              <path d={d} className={styles.track} />
            </g>
          ))}
          {lines(future).map((d, i) => (
            <g key={`f${i}`}>
              <path d={d} className={styles.casing} />
              <path d={d} className={styles.track} />
            </g>
          ))}
          {station && (
            <g>
              <circle cx={x(station.lon)} cy={y(station.lat)} r={5} className={styles.station} />
              <text x={x(station.lon) + 9} y={y(station.lat) + 4} className={styles.mapLabel}>
                Station
              </text>
            </g>
          )}
          {current && <circle cx={x(current.lon_deg)} cy={y(current.lat_deg)} r={6} className={styles.now} />}
          {hovered && <circle cx={x(hovered.lon_deg)} cy={y(hovered.lat_deg)} r={6} className={styles.hoverRing} />}
        </svg>
        {hovered && (
          <Tooltip x={x(hovered.lon_deg)} y={y(hovered.lat_deg)} width={width}>
            <strong>{formatWhen(hovered.time)}</strong>
            <span>
              {formatLatLon(hovered.lat_deg, "lat")}, {formatLatLon(hovered.lon_deg, "lon")}
            </span>
            <span className={chartStyles.tooltipLabel}>height {hovered.height_km.toFixed(1)} km</span>
          </Tooltip>
        )}
      </div>
    </ChartFrame>
  );
}
