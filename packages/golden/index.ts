/**
 * Typed access to the golden vectors in transfers.json.
 *
 * The same file is read by the Python tests (services/api/tests/golden_vectors.py).
 * The values come from packages/golden/derive.py; never edit them by hand.
 */
import propagationData from "./propagation.json" with { type: "json" };
import satelliteParityData from "./satellite_parity.json" with { type: "json" };
import transfers from "./transfers.json" with { type: "json" };

export type GoldenKind =
  | "hohmann"
  | "bi_elliptic"
  | "plane_change"
  | "orbit_period"
  | "j2_raan_drift"
  | "j2_secular"
  | "rocket_equation";

export type GoldenTolerance = { abs: number; rel?: never } | { rel: number; abs?: never };

export interface GoldenCase {
  id: string;
  kind: GoldenKind;
  description: string;
  inputs: Record<string, number | string>;
  expected?: Record<string, number>;
  tolerance?: GoldenTolerance;
  expected_error?: string;
  implemented_by: "aerospace-mcp" | "orbital-core";
  source: string;
}

export interface GoldenFile {
  schema_version: 1;
  description: string;
  constants: Record<string, number>;
  cases: GoldenCase[];
}

const KINDS: ReadonlySet<string> = new Set<GoldenKind>([
  "hohmann",
  "bi_elliptic",
  "plane_change",
  "orbit_period",
  "j2_raan_drift",
  "j2_secular",
  "rocket_equation",
]);

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isNumberRecord(value: unknown): value is Record<string, number> {
  return isRecord(value) && Object.values(value).every((v) => typeof v === "number");
}

function parseCase(raw: unknown, index: number): GoldenCase {
  const where = `cases[${index}]`;
  if (!isRecord(raw)) throw new Error(`${where} is not an object`);
  const { id, kind, description, inputs, expected, tolerance, expected_error } = raw;
  if (typeof id !== "string" || typeof description !== "string" || typeof raw.source !== "string") {
    throw new Error(`${where}: id, description and source must be strings`);
  }
  if (typeof kind !== "string" || !KINDS.has(kind)) throw new Error(`${id}: unknown kind ${String(kind)}`);
  if (raw.implemented_by !== "aerospace-mcp" && raw.implemented_by !== "orbital-core") {
    throw new Error(`${id}: unknown implemented_by`);
  }
  if (!isRecord(inputs)) throw new Error(`${id}: inputs must be an object`);
  if ((expected === undefined) === (expected_error === undefined)) {
    throw new Error(`${id}: exactly one of expected / expected_error`);
  }
  if (expected !== undefined) {
    if (!isNumberRecord(expected)) throw new Error(`${id}: expected values must be numbers`);
    const tol = isRecord(tolerance) ? tolerance : {};
    const hasAbs = typeof tol.abs === "number";
    const hasRel = typeof tol.rel === "number";
    if (hasAbs === hasRel) throw new Error(`${id}: tolerance is either abs or rel`);
  }
  return raw as unknown as GoldenCase;
}

/** Validates the parsed JSON so a malformed file fails loudly, not as NaN. */
export function parseGolden(raw: unknown): GoldenFile {
  if (!isRecord(raw) || raw.schema_version !== 1) throw new Error("unsupported golden file");
  if (!isNumberRecord(raw.constants) || !Array.isArray(raw.cases)) {
    throw new Error("golden file needs numeric constants and a cases array");
  }
  raw.cases.forEach(parseCase);
  return raw as unknown as GoldenFile;
}

export const golden: GoldenFile = parseGolden(transfers);

/** Whether `actual` matches the expected value of `field` within the case's tolerance. */
export function withinTolerance(goldenCase: GoldenCase, field: string, actual: number): boolean {
  const expected = goldenCase.expected?.[field];
  const tolerance = goldenCase.tolerance;
  if (expected === undefined || tolerance === undefined) {
    throw new Error(`${goldenCase.id} has no expected value for ${field}`);
  }
  const allowed =
    tolerance.abs !== undefined ? tolerance.abs : (tolerance.rel ?? 0) * Math.abs(expected);
  return Math.abs(actual - expected) <= allowed;
}

// ------------------------------------------------------------------ propagation

export type Triple = [number, number, number];

export interface KeplerSample {
  t_s: number;
  position_m: Triple;
  velocity_ms: Triple;
}

export interface KeplerCase {
  id: string;
  description: string;
  elements: {
    semi_major_axis_m: number;
    eccentricity: number;
    inclination_deg: number;
    raan_deg: number;
    arg_periapsis_deg: number;
    mean_anomaly_at_epoch_deg: number;
  };
  period_s: number;
  tolerance: { position_m: number; velocity_ms: number };
  samples: KeplerSample[];
}

export interface GmstCase {
  id: string;
  utc: string;
  gmst_deg: number;
  tolerance_deg: number;
  source: string;
}

export interface PropagationFile {
  schema_version: 1;
  description: string;
  constants: { mu_earth_m3s2: number };
  kepler: KeplerCase[];
  gmst: GmstCase[];
}

function isTriple(value: unknown): value is Triple {
  return Array.isArray(value) && value.length === 3 && value.every((v) => typeof v === "number");
}

/** Validates propagation.json so a malformed file fails loudly. */
export function parsePropagation(raw: unknown): PropagationFile {
  if (!isRecord(raw) || raw.schema_version !== 1) throw new Error("unsupported propagation file");
  const { kepler, gmst } = raw;
  if (!Array.isArray(kepler) || !Array.isArray(gmst)) throw new Error("missing kepler or gmst");
  for (const c of kepler) {
    if (!isRecord(c) || !isRecord(c.elements) || !Array.isArray(c.samples)) {
      throw new Error("malformed kepler case");
    }
    for (const s of c.samples) {
      if (!isRecord(s) || typeof s.t_s !== "number" || !isTriple(s.position_m) || !isTriple(s.velocity_ms)) {
        throw new Error(`malformed sample in ${String(c.id)}`);
      }
    }
  }
  for (const g of gmst) {
    if (!isRecord(g) || typeof g.utc !== "string" || typeof g.gmst_deg !== "number") {
      throw new Error("malformed gmst case");
    }
  }
  return raw as unknown as PropagationFile;
}

export const propagation: PropagationFile = parsePropagation(propagationData);

// ------------------------------------------------------------------ satellite parity

export interface ParityCheck {
  /** Seconds after start_utc. */
  t_s: number;
  utc: string;
  /** Exact SGP4 position. */
  r_teme_km: Triple;
  /** Astropy's WGS-84 coordinates, with IERS UT1 and polar motion. */
  lat_deg: number;
  lon_deg: number;
  height_km: number;
}

/**
 * satellite_parity.json: an SGP4 ephemeris of the ISS as the API serves it, and
 * what the 3D view must make of it. Generated by the backend
 * (services/api/scripts/derive_satellite_parity.py), not derived independently.
 */
export interface SatelliteParityFile {
  description: string;
  norad_id: number;
  epoch: string;
  frame: "TEME";
  start_utc: string;
  step_s: number;
  interpolation_error_m: number;
  t_s: number[];
  r_km: Triple[];
  v_km_s: Triple[];
  checks: ParityCheck[];
  tolerance: { teme_km: number; lat_lon_deg: number; height_km: number };
}

/** Validates satellite_parity.json so a malformed file fails loudly. */
export function parseSatelliteParity(raw: unknown): SatelliteParityFile {
  if (!isRecord(raw) || raw.frame !== "TEME" || typeof raw.start_utc !== "string") {
    throw new Error("unsupported satellite parity file");
  }
  const { t_s, r_km, v_km_s, checks, tolerance } = raw;
  if (!Array.isArray(t_s) || !Array.isArray(r_km) || !Array.isArray(v_km_s) || !Array.isArray(checks)) {
    throw new Error("satellite parity file needs t_s, r_km, v_km_s and checks");
  }
  if (t_s.length !== r_km.length || t_s.length !== v_km_s.length) throw new Error("ephemeris arrays differ in length");
  if (!r_km.every(isTriple) || !v_km_s.every(isTriple)) throw new Error("malformed ephemeris state");
  for (const c of checks) {
    if (!isRecord(c) || typeof c.t_s !== "number" || !isTriple(c.r_teme_km) || typeof c.lat_deg !== "number") {
      throw new Error("malformed parity check");
    }
  }
  if (!isNumberRecord(tolerance)) throw new Error("satellite parity file needs numeric tolerances");
  return raw as unknown as SatelliteParityFile;
}

export const satelliteParity: SatelliteParityFile = parseSatelliteParity(satelliteParityData);
