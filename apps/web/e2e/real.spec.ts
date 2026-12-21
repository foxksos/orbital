import { satelliteParity as parity } from "@orbital/golden";
import { expect, type Page, test } from "@playwright/test";

/** "51.48° N" → 51.48, "121.41° W" → −121.41. */
function degrees(text: string): number {
  const match = /([\d.]+)° ([NSEW])/.exec(text);
  if (!match) throw new Error(`unexpected readout ${text}`);
  return Number(match[1]) * (match[2] === "S" || match[2] === "W" ? -1 : 1);
}

test("a satellite the catalog lacks is listed with the API's explanation", async ({ page }) => {
  // The e2e data directory is empty: no element sets.
  await page.goto("/?sats=25544");
  const list = page.getByRole("list", { name: "Real satellites" });
  await expect(list).toContainText("NORAD 25544");
  await expect(list).toContainText("There is no element set for 25544 in the catalog");
  // Shown alone: the presets are off. Nothing to follow: no positions.
  await expect(page.getByLabel("ISS-like")).not.toBeChecked();
  await expect(page.getByRole("button", { name: "Follow", exact: true })).toBeDisabled();
  await page.getByRole("button", { name: "Remove NORAD 25544" }).click();
  await expect(page.getByText("Find one by name or NORAD number")).toBeVisible();
  await expect.poll(() => new URL(page.url()).searchParams.get("sats")).toBeNull();
});

/**
 * The API's ephemeris for the ISS fixture (packages/golden/satellite_parity.json,
 * written by the backend) served to the browser: the 3D view must put the ISS
 * where SGP4 and Astropy do.
 */
async function serveParityEphemeris(page: Page) {
  await page.route("**/api/v1/analysis/satellites/25544/ephemeris**", (route) =>
    route.fulfill({
      json: {
        element_set: {
          norad_id: 25544,
          object_name: "ISS (ZARYA)",
          object_id: "1998-067A",
          regime: "LEO",
          epoch: parity.epoch,
          perigee_km: 412.8,
          apogee_km: 422.2,
          inclination_deg: 51.63,
          period_min: 92.9,
          snapshot: {
            id: 1,
            group: "stations",
            downloaded_at: "2026-12-19T12:00:00Z",
            objects: 17,
            epoch_min: null,
            epoch_max: null,
            fetch_id: 1,
            sha256: "ab".repeat(32),
            url: "https://celestrak.org/NORAD/elements/gp.php?GROUP=stations&FORMAT=csv",
          },
        },
        frame: "TEME",
        start: parity.start_utc,
        step_s: parity.step_s,
        t_s: parity.t_s,
        r_km: parity.r_km,
        v_km_s: parity.v_km_s,
        interpolation_error_m: parity.interpolation_error_m,
        model: {
          propagator: "SGP4",
          frames: "TEME",
          earth_orientation: "IERS",
          accuracy: "SGP4 is accurate to about 1 km at the element set's epoch.",
        },
      },
    }),
  );
}

test("a real satellite flies where SGP4 and Astropy put it", async ({ page }) => {
  await serveParityEphemeris(page);
  // The clock starts at the ephemeris' first sample (to the millisecond).
  const epoch = new Date(Date.parse(parity.start_utc)).toISOString();
  await page.goto(`/?sats=25544&epoch=${epoch}`);
  await expect(page.locator("canvas")).toBeVisible();
  await page.getByRole("button", { name: "Pause" }).click();
  const checks = parity.checks.filter((c) => Number.isInteger(c.t_s)).slice(0, 3);
  // Inside the ephemeris: the URL's epoch is rounded to the millisecond, 0.4 ms before it starts.
  await page.getByLabel("Elapsed simulation time").fill(String(checks[0]!.t_s));

  // Labeled with the model and the data age (following it, so the Earth never hides it).
  await expect(page.getByLabel("Selected satellite")).toHaveValue("sat-25544");
  await page.getByRole("button", { name: "Follow", exact: true }).click();
  await expect(page.locator("div", { hasText: /^ISS \(ZARYA\) · SGP4 · [\d.]+ h old$/ }).last()).toBeVisible();

  for (const check of checks) {
    await page.getByLabel("Elapsed simulation time").fill(String(check.t_s));
    // Readouts are rounded to 0.01° and 0.1 km.
    await expect
      .poll(async () => Math.abs(degrees(await page.getByTestId("real-latitude").innerText()) - check.lat_deg))
      .toBeLessThanOrEqual(0.006);
    const lon = degrees(await page.getByTestId("real-longitude").innerText());
    expect(Math.abs(lon - check.lon_deg)).toBeLessThanOrEqual(0.006);
    const height = Number((await page.getByTestId("real-height").innerText()).replace(/[^\d.]/g, ""));
    expect(Math.abs(height - check.height_km)).toBeLessThanOrEqual(0.06);
  }
  await expect(page.getByTestId("real-source")).toContainText("snapshot 1 of stations (download #1)");
  await expect(page.getByRole("link", { name: /Satellite page/ })).toHaveAttribute("href", "/satellites/25544");
});
