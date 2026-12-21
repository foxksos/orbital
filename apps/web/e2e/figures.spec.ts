import { expect, type Page, test } from "@playwright/test";

/**
 * R4's charts in a real browser: the population scatter draws its dots on canvas, and every
 * chart offers its figure as a download. The e2e data directory is empty, so the catalog is
 * served to the browser here; the figures themselves are tested against the API in
 * services/api/tests/test_figures.py.
 */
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

async function serveCatalog(page: Page) {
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

test("the population scatter draws every object and offers its figure", async ({ page }) => {
  await serveCatalog(page);
  await page.goto("/data");
  await page.getByRole("button", { name: "Population" }).click();
  const scatter = page.getByTestId("scatter-chart");
  await expect(scatter).toContainText("Outlined: 2 objects at 375–400 km, 40–42°");
  // The dots are on the canvas: some of its pixels are painted.
  const painted = () =>
      scatter.locator("canvas").evaluate((canvas: HTMLCanvasElement) => {
        const { data } = canvas.getContext("2d")!.getImageData(0, 0, canvas.width, canvas.height);
        let painted = 0;
        for (let k = 3; k < data.length; k += 4) if (data[k]! > 0) painted++;
        return painted;
      });
  await expect.poll(painted).toBeGreaterThan(20);
  // And again on the canvas that comes back after the table.
  await scatter.getByRole("button", { name: "Table" }).click();
  await scatter.getByRole("button", { name: "Chart" }).click();
  await expect.poll(painted).toBeGreaterThan(20);
  // The pointer reads the nearest object.
  const surface = scatter.getByRole("img", { name: /3 objects by inclination and mean altitude/ });
  await surface.scrollIntoViewIfNeeded();
  const box = (await surface.boundingBox())!;
  const at = (inclination: number, km: number) => ({
    x: box.x + 60 + (inclination / 180) * (box.width - 84),
    y: box.y + 268 - ((km - 100) / 1_900) * 252,
  });
  const iss = at(51.63, 417.5);
  await page.mouse.move(iss.x + 3, iss.y - 2);
  await expect(scatter.getByRole("status")).toContainText("ISS (ZARYA)");
  // Its figure is a download of the API's figure for the same view. (Downloads bypass
  // page.route, so the empty e2e catalog answers it; the API's figures are tested in
  // services/api/tests/test_figures.py.)
  const download = page.waitForEvent("download");
  await scatter.getByRole("link", { name: "SVG" }).click();
  const url = new URL((await download).url());
  expect(url.pathname + url.search).toBe("/api/v1/data/scatter/figure?group=stations&scope=low&format=svg");
  await expect(page.getByTestId("regime-chart").getByRole("link", { name: "PNG" })).toHaveAttribute(
    "href",
    "/api/v1/data/statistics/figure?group=stations&chart=regimes&format=png",
  );
});

test("a population report downloads under the name the API gives it", async ({ page }) => {
  await serveCatalog(page);
  let asked: unknown = null;
  await page.route("**/api/v1/reports", (route) => {
    asked = route.request().postDataJSON();
    return route.fulfill({
      body: "zip",
      contentType: "application/zip",
      headers: { "content-disposition": 'attachment; filename="orbital-report-stations.zip"' },
    });
  });
  await page.goto("/data");
  await page.getByRole("button", { name: "Population" }).click();
  await page.getByRole("button", { name: "Create a report" }).click();
  await page.getByRole("textbox", { name: "Notes (Markdown)" }).fill("Why it matters.");
  await expect(page.getByText("The library is empty.")).toBeVisible();
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "Download report" }).click();
  expect((await download).suggestedFilename()).toBe("orbital-report-stations.zip");
  expect(asked).toEqual({ kind: "population", group: "stations", snapshot: 1, notes: "Why it matters.", papers: [] });
});
