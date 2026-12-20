/**
 * Pure helpers for the `/api/*` route that forwards browser requests to the
 * FastAPI service. Keeping the browser on one origin avoids CORS, keeps the API
 * address a runtime setting, and streams response bodies through unchanged.
 */

/** First path segments the proxy forwards; anything else is a 404. */
const ALLOWED_ROOTS = new Set(["health", "v1"]);

export const FORWARDED_REQUEST_HEADERS = [
  "accept",
  "content-type",
  "last-event-id",
  // The API refuses what a browser sends on behalf of another site.
  "sec-fetch-site",
] as const;
export const FORWARDED_RESPONSE_HEADERS = [
  "content-type",
  "cache-control",
  "retry-after",
  // File names for downloads (BibTeX) and PDFs shown inline.
  "content-disposition",
] as const;

const DEFAULT_API_URL = "http://127.0.0.1:8000";

/** Where the FastAPI service listens, read at request time (`ORBITAL_API_URL`). */
export function apiBaseUrl(env: Record<string, string | undefined> = process.env): string {
  return env.ORBITAL_API_URL?.trim() || DEFAULT_API_URL;
}

/**
 * The upstream URL for `/api/<segments>?<search>`, or `null` when the path is
 * not one the proxy serves.
 */
export function upstreamUrl(base: string, segments: readonly string[], search: string): URL | null {
  const [root] = segments;
  if (root === undefined || !ALLOWED_ROOTS.has(root)) return null;
  if (segments.some((s) => s === "" || s === "." || s === "..")) return null;
  const url = new URL(`${base.replace(/\/+$/, "")}/${segments.map(encodeURIComponent).join("/")}`);
  url.search = search;
  return url;
}

/**
 * Whether to stream the browser's request body upstream. Only methods with a
 * body do: a bodiless DELETE given an (empty, never-closed) stream hangs.
 */
export function hasRequestBody(method: string): boolean {
  return ["POST", "PUT", "PATCH"].includes(method.toUpperCase());
}

/** A copy of `headers` that keeps only the allowlisted names. */
export function pickHeaders(headers: Headers, names: readonly string[]): Headers {
  const picked = new Headers();
  for (const name of names) {
    const value = headers.get(name);
    if (value !== null) picked.set(name, value);
  }
  return picked;
}
