import type { Page } from "@playwright/test";

/** A small catalog served to the browser: the e2e data directory is empty. */
const SNAPSHOT = {
  id: 1,
  group: "stations",
  downloaded_at: "2026-12-19T12:00:00Z",
  objects: 3,
  epoch_min: "2026-12-19T03:01:34Z",
  epoch_max: "2026-12-19T09:12:58Z",
  fetch_id: 1,
  sha256: "ab".repeat(32),
  url: "https://celestrak.org/NORAD/elements/gp.php?GROUP=stations&FORMAT=csv",
};
const HISTOGRAM = (edges: number[]) => ({
  quantity: "q",
  unit: "u",
  scale: "linear",
  edges,
  counts: edges.slice(1).map((_, k) => (k === 0 ? 3 : 0)),
  below: 0,
  above: 0,
  unknown: 0,
});

export async function serveCatalog(page: Page) {
  await page.route("**/api/v1/data/groups", (route) =>
    route.fulfill({
      json: {
        groups: [{ name: "stations", title: "Space stations", section: "Special interest", tracked: false, snapshot: SNAPSHOT, next_download_at: null }],
        auto_refresh: false,
        check_every_s: 600,
      },
    }),
  );
  await page.route("**/api/v1/data/satellites?**", (route) =>
    route.fulfill({ json: { snapshot: SNAPSHOT, satellites: [], total: 3, limit: 50, offset: 0, regimes: { LEO: 3 }, model: "GP." } }),
  );
  await page.route("**/api/v1/data/statistics?**", (route) =>
    route.fulfill({
      json: {
        snapshot: SNAPSHOT,
        total: 3,
        regimes: ["LEO", "MEO", "GEO", "HEO", "Other", "Unknown"].map((regime) => ({ regime, count: regime === "LEO" ? 3 : 0, definition: "." })),
        altitude_low: HISTOGRAM([100, 125, 150]),
        altitude: HISTOGRAM([100, 125.9, 158.5]),
        inclination: HISTOGRAM([0, 2, 4]),
        median_altitude_km: 417,
        stale: 0,
        model: "Mean altitude.",
      },
    }),
  );
  await page.route("**/api/v1/data/scatter?**", (route) =>
    route.fulfill({
      json: {
        snapshot: SNAPSHOT,
        total: 3,
        unknown: 0,
        norad_id: [25544, 48274, 53239],
        object_name: ["ISS (ZARYA)", "CSS (TIANHE)", "CSS (WENTIAN)"],
        inclination_deg: [51.63, 41.47, 41.47],
        mean_altitude_km: [417.5, 384.2, 384.3],
        densest_low: [{ altitude_min_km: 375, altitude_max_km: 400, inclination_min_deg: 40, inclination_max_deg: 42, count: 2 }],
        densest_all: [],
        model: "Mean altitude.",
      },
    }),
  );
}
