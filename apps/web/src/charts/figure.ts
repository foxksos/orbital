/**
 * Report figures: each chart's data endpoint has a sibling `…/figure` that draws the same
 * result with Matplotlib (docs/adr/0012). A chart links to it with its own query.
 */

export type FigureFormat = "svg" | "png";
type Param = string | number | boolean | null | undefined;

/** `/api/v1/…?k=v` for a path and its parameters; empty ones are left out. */
export function apiUrl(path: string, params: Record<string, Param> = {}): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== null && value !== "") search.set(key, String(value));
  }
  const query = search.toString();
  return `/api${path}${query ? `?${query}` : ""}`;
}

/** The figure's URL in one format (the base already carries the chart's own query). */
export function figureHref(base: string, format: FigureFormat): string {
  const [path, query = ""] = base.split("?", 2);
  const search = new URLSearchParams(query);
  search.set("format", format);
  return `${path}?${search.toString()}`;
}
