/**
 * Illustrative Earth orbits for the 3D view. Elements are nominal textbook
 * values, not live positions of real spacecraft (no TLEs, no ephemerides).
 */
import { R_EARTH_M } from "@/physics/constants";
import type { OrbitElements } from "@/physics/kepler";
import { gmstRad } from "@/physics/time";
import { color } from "@/styles/tokens";

export interface SatelliteDef {
  id: string;
  name: string;
  orbitId: string;
  /** Mean anomaly at the scenario epoch, radians. */
  meanAnomalyAtEpoch: number;
}

export interface OrbitDef {
  id: string;
  elements: OrbitElements;
}

export interface Preset {
  id: string;
  name: string;
  description: string;
  color: string;
  orbits: OrbitDef[];
  satellites: SatelliteDef[];
}

const DEG = Math.PI / 180;

function single(
  id: string,
  name: string,
  description: string,
  colorHex: string,
  elements: OrbitElements,
  meanAnomalyAtEpoch: number,
): Preset {
  return {
    id,
    name,
    description,
    color: colorHex,
    orbits: [{ id, elements }],
    satellites: [{ id: `${id}-1`, name, orbitId: id, meanAnomalyAtEpoch }],
  };
}

/** Presets at a scenario epoch (the GEO satellite is placed over a longitude). */
export function presetsAt(epochMs: number): Preset[] {
  const geoLongitude = 0; // degrees east: over the Gulf of Guinea
  const gps: Preset = {
    id: "gps",
    name: "GPS-like",
    description: "Nominal 6 planes × 4 slots, 20,180 km, i = 55°",
    color: color.seriesNeutral,
    orbits: [],
    satellites: [],
  };
  for (let plane = 0; plane < 6; plane++) {
    const orbitId = `gps-${plane + 1}`;
    gps.orbits.push({
      id: orbitId,
      elements: {
        semi_major_axis_m: 26_560e3,
        eccentricity: 0,
        inclination_deg: 55,
        raan_deg: 60 * plane,
        arg_periapsis_deg: 0,
      },
    });
    for (let slot = 0; slot < 4; slot++) {
      gps.satellites.push({
        id: `${orbitId}-${slot + 1}`,
        name: `GPS ${"ABCDEF"[plane]}${slot + 1}`,
        orbitId,
        meanAnomalyAtEpoch: (90 * slot + 15 * plane) * DEG,
      });
    }
  }
  return [
    single(
      "iss",
      "ISS-like",
      "420 km, i = 51.64°: low Earth orbit, ~93 min",
      color.series1,
      {
        semi_major_axis_m: R_EARTH_M + 420e3,
        eccentricity: 0.0005,
        inclination_deg: 51.64,
        raan_deg: 45,
        arg_periapsis_deg: 0,
      },
      0,
    ),
    single(
      "geo",
      "GEO",
      "35,786 km, equatorial: one turn per sidereal day",
      color.series2,
      {
        semi_major_axis_m: 42_164e3,
        eccentricity: 0,
        inclination_deg: 0,
        raan_deg: 0,
        arg_periapsis_deg: 0,
      },
      // A circular equatorial orbit's mean anomaly is its right ascension; the
      // satellite sits over longitude λ when that equals GMST + λ.
      gmstRad(epochMs) + geoLongitude * DEG,
    ),
    single(
      "molniya",
      "Molniya",
      "e = 0.74, i = 63.4°, apogee over the north: 12 h",
      color.series3,
      {
        semi_major_axis_m: 26_600e3,
        eccentricity: 0.74,
        inclination_deg: 63.4,
        raan_deg: 100,
        arg_periapsis_deg: 270,
      },
      0,
    ),
    gps,
  ];
}

export const DEFAULT_ACTIVE = ["iss", "geo", "molniya"] as const;

export const CUSTOM_PRESET_ID = "custom";

/** An orbit offered by the assistant (altitudes above the equatorial radius). */
export interface CustomOrbitDef {
  periapsis_altitude_km: number;
  apoapsis_altitude_km: number;
  inclination_deg: number;
  raan_deg: number;
  arg_periapsis_deg: number;
}

/** The assistant's orbit as a preset, with one satellite starting at periapsis. */
export function customPreset(orbit: CustomOrbitDef): Preset {
  const rp = R_EARTH_M + orbit.periapsis_altitude_km * 1_000;
  const ra = R_EARTH_M + orbit.apoapsis_altitude_km * 1_000;
  const n = (v: number) => v.toLocaleString("en-US", { maximumFractionDigits: 3 });
  const shape =
    rp === ra
      ? `${n(orbit.periapsis_altitude_km)} km circular`
      : `${n(orbit.periapsis_altitude_km)} × ${n(orbit.apoapsis_altitude_km)} km`;
  return single(
    CUSTOM_PRESET_ID,
    "Assistant orbit",
    `${shape}, i = ${n(orbit.inclination_deg)}° (from the assistant)`,
    color.series1,
    {
      semi_major_axis_m: (rp + ra) / 2,
      eccentricity: (ra - rp) / (ra + rp),
      inclination_deg: orbit.inclination_deg,
      raan_deg: orbit.raan_deg,
      arg_periapsis_deg: orbit.arg_periapsis_deg,
    },
    0,
  );
}
