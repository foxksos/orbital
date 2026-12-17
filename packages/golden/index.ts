/**
 * Typed access to the golden vectors in transfers.json.
 *
 * The same file is read by the Python tests (services/api/tests/golden_vectors.py).
 * The values come from packages/golden/derive.py; never edit them by hand.
 */
import transfers from "./transfers.json" with { type: "json" };

export type GoldenKind =
  | "hohmann"
  | "bi_elliptic"
  | "plane_change"
  | "orbit_period"
  | "j2_raan_drift";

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
