/** Display formatting for readouts. Values arrive in SI units. */

const pad = (n: number, width = 2) => String(Math.floor(n)).padStart(width, "0");

/** "2026-12-18 14:03:22 UTC" */
export function formatUtc(ms: number): string {
  const d = new Date(Math.round(ms / 1000) * 1000);
  return (
    `${d.getUTCFullYear()}-${pad(d.getUTCMonth() + 1)}-${pad(d.getUTCDate())} ` +
    `${pad(d.getUTCHours())}:${pad(d.getUTCMinutes())}:${pad(d.getUTCSeconds())} UTC`
  );
}

/** "T+ 02:03:04", or "T+ 1 d 02:03:04" past a day. */
export function formatElapsed(seconds: number): string {
  const s = Math.max(0, Math.floor(seconds));
  const days = Math.floor(s / 86_400);
  const clock = `${pad((s % 86_400) / 3_600)}:${pad((s % 3_600) / 60)}:${pad(s % 60)}`;
  return days > 0 ? `T+ ${days} d ${clock}` : `T+ ${clock}`;
}

/** Duration for orbit periods: "92.97 min", "11.99 h". */
export function formatPeriod(seconds: number): string {
  return seconds < 3 * 3_600 ? `${(seconds / 60).toFixed(2)} min` : `${(seconds / 3_600).toFixed(2)} h`;
}

const kmFormat = new Intl.NumberFormat("en-US", { maximumFractionDigits: 0 });

/** "35,786 km" (whole kilometers: the model's precision, not the display's). */
export function formatKm(meters: number): string {
  return `${kmFormat.format(meters / 1_000)} km`;
}

/** "7.660 km/s" */
export function formatSpeed(ms: number): string {
  return `${(ms / 1_000).toFixed(3)} km/s`;
}

/** "×600", "×10,000" */
export function formatRate(rate: number): string {
  return `×${kmFormat.format(rate)}`;
}
