import { expect, type Page, test } from "@playwright/test";

const EPOCH = "2026-12-18T12:00:00Z";

/** Seconds from a "T+ hh:mm:ss" or "T+ d d hh:mm:ss" readout. */
async function elapsedSeconds(page: Page): Promise<number> {
  const text = await page.getByTestId("sim-elapsed").innerText();
  const match = /T\+ (?:(\d+) d )?(\d\d):(\d\d):(\d\d)/.exec(text);
  if (!match) throw new Error(`unexpected readout ${text}`);
  const [, d, h, m, s] = match;
  return Number(d ?? 0) * 86_400 + Number(h) * 3_600 + Number(m) * 60 + Number(s);
}

function kilometers(text: string): number {
  return Number(text.replace(/[^\d.]/g, ""));
}

test.beforeEach(async ({ page }) => {
  await page.goto(`/?epoch=${EPOCH}`);
  await expect(page.locator("canvas")).toBeVisible();
});

test("the 3D view animates the selected satellite with API-backed readouts", async ({ page }) => {
  // From the default camera the ISS-like satellite is behind the Earth for its first 1,930 s:
  // look at it an hour in, when it is in view (waiting for it raced the runner's speed).
  await page.getByRole("button", { name: "Pause" }).click();
  await page.getByLabel("Elapsed simulation time").fill("3600");
  // The frame loop positions labels: a visible label means the scene is rendering.
  await expect(page.locator("div", { hasText: /^ISS-like$/ }).last()).toBeVisible();

  await expect(page.getByTestId("orbit-period")).toHaveText("92.97 min"); // from the API
  const altitude = kilometers(await page.getByTestId("live-altitude").innerText());
  expect(altitude).toBeGreaterThanOrEqual(416);
  expect(altitude).toBeLessThanOrEqual(424);

  await page.getByRole("button", { name: "Play" }).click();
  const before = await elapsedSeconds(page);
  await expect.poll(() => elapsedSeconds(page)).toBeGreaterThan(before);
  await expect(page.getByTestId("sim-utc")).toContainText("2026-12-18");
});

test("time controls pause, change rate and scrub", async ({ page }) => {
  await page.getByRole("button", { name: "Pause" }).click();
  await page.getByRole("button", { name: "×10,000" }).click();
  await expect(page.getByRole("button", { name: "×10,000" })).toHaveAttribute("aria-pressed", "true");

  await page.getByLabel("Elapsed simulation time").fill("3600");
  await expect(page.getByTestId("sim-elapsed")).toHaveText("T+ 01:00:00");
  await expect(page.getByTestId("sim-utc")).toHaveText("2026-12-18 13:00:00 UTC");
  await page.waitForTimeout(500);
  await expect(page.getByTestId("sim-elapsed")).toHaveText("T+ 01:00:00"); // still paused

  await page.getByRole("button", { name: "Play" }).click();
  await expect.poll(() => elapsedSeconds(page)).toBeGreaterThan(3_600);
});

test("presets switch on and off, and any satellite can be selected", async ({ page }) => {
  await page.getByLabel("GPS-like").check();
  await page.getByLabel("Selected satellite").selectOption({ label: "GPS C3" });

  await expect(page.getByTestId("orbit-period")).toHaveText("11.97 h");
  const altitude = kilometers(await page.getByTestId("live-altitude").innerText());
  expect(altitude).toBeGreaterThan(20_150);
  expect(altitude).toBeLessThan(20_200);

  await page.getByLabel("GPS-like").uncheck();
  await expect(page.getByLabel("Selected satellite")).toHaveValue("");
  await expect(page.getByRole("button", { name: "Follow" })).toBeDisabled();
});

test("camera presets switch views", async ({ page }) => {
  for (const name of ["GEO", "Follow", "Earth"]) {
    const button = page.getByRole("button", { name, exact: true });
    await button.click();
    await expect(button).toHaveAttribute("aria-pressed", "true");
  }
});
