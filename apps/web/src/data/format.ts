/** Formatting for the data pages: durations, times, sizes and log outcomes. */

/** "3 s", "15 min", "2 h", "1 day", "1.5 h" */
export function formatDuration(seconds: number): string {
  const trim = (v: number) => Number(v.toFixed(2)).toString();
  if (seconds >= 86_400 && seconds % 86_400 === 0) {
    const days = seconds / 86_400;
    return `${trim(days)} ${days === 1 ? "day" : "days"}`;
  }
  if (seconds >= 3_600) return `${trim(seconds / 3_600)} h`;
  if (seconds >= 60) return `${trim(seconds / 60)} min`;
  return `${trim(seconds)} s`;
}

/** "2026-12-20 14:05:09 UTC" from an ISO 8601 timestamp. */
export function formatWhen(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return `${d.toISOString().slice(0, 19).replace("T", " ")} UTC`;
}

/** "512 B", "48.2 kB", "3.1 MB" (decimal units). */
export function formatBytes(bytes: number): string {
  if (bytes < 1_000) return `${bytes} B`;
  if (bytes < 1_000_000) return `${(bytes / 1_000).toFixed(1)} kB`;
  return `${(bytes / 1_000_000).toFixed(1)} MB`;
}

export const OUTCOME_LABEL: Record<string, string> = {
  downloaded: "Downloaded",
  not_modified: "Unchanged (HTTP 304)",
  cached: "Served locally",
  refused: "Refused by the rules",
  http_error: "HTTP error",
  network_error: "Network error",
};

/** A number with thousands separators and fixed decimals, or a dash. */
export function formatNumber(value: number | null | undefined, decimals = 0): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return "–";
  return value.toLocaleString("en-US", { minimumFractionDigits: decimals, maximumFractionDigits: decimals });
}

/** "4.2 h", "3.5 days", "2.1 years": the age of an element set. Some are
 * published ahead of their epoch (predictions): "in 2.3 h". */
export function formatAge(days: number): string {
  if (days < 0) return `in ${formatAge(-days)}`;
  if (days < 1) return `${(days * 24).toFixed(1)} h`;
  if (days < 365) return `${days.toFixed(1)} days`;
  return `${(days / 365.25).toFixed(1)} years`;
}
