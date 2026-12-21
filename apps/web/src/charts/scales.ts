/** Scales and ticks for the SVG charts. */

export type Scale = (value: number) => number;

export function linearScale([d0, d1]: [number, number], [r0, r1]: [number, number]): Scale {
  const span = d1 - d0 || 1;
  return (v) => r0 + ((v - d0) / span) * (r1 - r0);
}

export function logScale([d0, d1]: [number, number], [r0, r1]: [number, number]): Scale {
  if (!(d0 > 0 && d1 > 0)) throw new RangeError("a log scale needs a positive domain");
  const l0 = Math.log10(d0);
  const span = Math.log10(d1) - l0 || 1;
  return (v) => r0 + ((Math.log10(v) - l0) / span) * (r1 - r0);
}

/** Round tick values (steps of 1, 2 or 5 × 10^k) covering [min, max]. */
export function niceLinearTicks(min: number, max: number, target = 5): number[] {
  if (!(max > min)) return [min];
  const rough = (max - min) / target;
  const magnitude = 10 ** Math.floor(Math.log10(rough));
  const step = ([1, 2, 5, 10].find((m) => m * magnitude >= rough) ?? 10) * magnitude;
  const ticks: number[] = [];
  for (let v = Math.ceil(min / step) * step; v <= max + step * 1e-9; v += step) {
    ticks.push(Number(v.toPrecision(12)));
  }
  return ticks;
}

/**
 * Ticks at 1, 2 and 5 × 10^k inside [min, max] (min > 0). A range too narrow
 * to hold three of those falls back to round linear steps.
 */
export function logTicks(min: number, max: number): number[] {
  const ticks: number[] = [];
  for (let k = Math.floor(Math.log10(min)); k <= Math.ceil(Math.log10(max)); k++) {
    for (const m of [1, 2, 5]) {
      const v = m * 10 ** k;
      if (v >= min * (1 - 1e-9) && v <= max * (1 + 1e-9)) ticks.push(Number(v.toPrecision(12)));
    }
  }
  return ticks.length >= 3 ? ticks : niceLinearTicks(min, max, 4).filter((v) => v >= min && v <= max);
}

/** The domain padded by a fraction of its span on both sides. */
export function padded([lo, hi]: [number, number], fraction = 0.08): [number, number] {
  const span = hi - lo || Math.abs(hi) || 1;
  return [lo - span * fraction, hi + span * fraction];
}

const full = new Intl.NumberFormat("en-US", { maximumFractionDigits: 0 });

/** Axis labels: in full under 10,000, compact above (one style per axis). */
export function axisFormatter(ticks: number[]): (v: number) => string {
  const compact = ticks.some((t) => Math.abs(t) >= 10_000);
  return (v) => {
    if (!compact) return full.format(v);
    if (Math.abs(v) >= 1e6) return `${Number((v / 1e6).toPrecision(3))}M`;
    if (Math.abs(v) >= 1e3) return `${Number((v / 1e3).toPrecision(3))}K`;
    return full.format(v);
  };
}

/** Flight times for axes: "1 h", "12 h", "2 d", "40 d". */
export function formatDuration(seconds: number): string {
  const hours = seconds / 3_600;
  if (hours < 1) return `${Number((seconds / 60).toPrecision(2))} min`;
  if (hours < 24) return `${Number(hours.toPrecision(2))} h`;
  return `${Number((hours / 24).toPrecision(2))} d`;
}

/** Index of the value in a sorted array closest to ``x``. */
export function nearestIndex(sorted: number[], x: number): number {
  let best = 0;
  for (let k = 1; k < sorted.length; k++) {
    if (Math.abs(sorted[k]! - x) < Math.abs(sorted[best]! - x)) best = k;
  }
  return best;
}

const HOUR = 3_600;
const DAY = 86_400;
const TIME_STEPS = [
  10 * 60, 30 * 60, HOUR, 2 * HOUR, 6 * HOUR, 12 * HOUR, DAY, 2 * DAY, 5 * DAY, 10 * DAY,
  20 * DAY, 50 * DAY, 100 * DAY, 200 * DAY, 500 * DAY,
];

/** Ticks for a log time axis at human values (hours, a day, days), at most ``max``. */
export function timeTicks(minS: number, maxS: number, max = 6): number[] {
  const inside = TIME_STEPS.filter((t) => t >= minS && t <= maxS);
  if (inside.length <= max) return inside;
  const stride = Math.ceil(inside.length / max);
  return inside.filter((_, k) => k % stride === 0);
}

const MINUTE_MS = 60_000;
const HOUR_MS = 3_600_000;
const DAY_MS = 86_400_000;
const UTC_STEPS = [
  5 * MINUTE_MS, 10 * MINUTE_MS, 15 * MINUTE_MS, 30 * MINUTE_MS, HOUR_MS, 2 * HOUR_MS, 3 * HOUR_MS,
  6 * HOUR_MS, 12 * HOUR_MS, DAY_MS, 2 * DAY_MS, 5 * DAY_MS, 10 * DAY_MS,
];
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** Ticks on a UTC time axis (ms) at round times, at most about ``target`` of them. */
export function utcTicks(startMs: number, endMs: number, target = 5): { ticks: number[]; stepMs: number } {
  const span = Math.max(endMs - startMs, 1);
  const stepMs = UTC_STEPS.find((s) => span / s <= target) ?? UTC_STEPS.at(-1)!;
  const ticks: number[] = [];
  // Steps of a day or less divide the day, so multiples from the Unix epoch fall on round UTC times.
  for (let t = Math.ceil(startMs / stepMs) * stepMs; t <= endMs; t += stepMs) ticks.push(t);
  return { ticks, stepMs };
}

/** "14:30" on a time axis; the date ("21 Dec") at midnight and for steps of a day or more. */
export function formatUtcTick(ms: number, stepMs: number): string {
  const d = new Date(ms);
  if (stepMs >= DAY_MS || (d.getUTCHours() === 0 && d.getUTCMinutes() === 0)) {
    return `${d.getUTCDate()} ${MONTHS[d.getUTCMonth()]}`;
  }
  return `${String(d.getUTCHours()).padStart(2, "0")}:${String(d.getUTCMinutes()).padStart(2, "0")}`;
}

/** Round ticks that enclose [min, max]: the first at or below min, the last at or above max,
 * so an axis drawn from first to last labels every gridline. */
export function enclosingTicks(min: number, max: number, target = 5): number[] {
  const inner = niceLinearTicks(min, max, target);
  if (inner.length < 2) return [min, max];
  const step = inner[1]! - inner[0]!;
  const ticks = [...inner];
  if (ticks[0]! > min) ticks.unshift(Number((ticks[0]! - step).toPrecision(12)));
  if (ticks.at(-1)! < max) ticks.push(Number((ticks.at(-1)! + step).toPrecision(12)));
  return ticks;
}
