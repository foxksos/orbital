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
