import { expect, test } from "@playwright/test";

const EPOCH = "2026-12-18T12:00:00Z";

test.beforeEach(async ({ page }) => {
  await page.goto(`/transfer?epoch=${EPOCH}`);
  await expect(page.getByTestId("comparison")).toBeVisible();
});

test("the M3 exit scenario: LEO 28.5° to GEO, with the model card's numbers", async ({ page }) => {
  const table = page.getByTestId("comparison");
  await expect(table.getByRole("row", { name: /Separate plane change/ })).toContainText("5,406.2 m/s");
  await expect(table.getByRole("row", { name: /Separate plane change/ })).toContainText("5.28 h");
  await expect(table.getByRole("row", { name: /Combined plane change/ })).toContainText("4,256.0 m/s");
  await expect(table.getByRole("row", { name: /Combined plane change/ })).toContainText("lowest Δv");
  await expect(table.getByRole("row", { name: /Bi-elliptic/ })).toContainText("4,401.6 m/s");
  await expect(table.getByRole("row", { name: /Hohmann/ }).first()).toContainText("Not applicable");

  const selected = page.getByTestId("selected-strategy");
  await expect(page.getByTestId("selected-total")).toHaveText("4,256.0 m/s");
  await expect(selected).toContainText("2,425.7 m/s");
  await expect(selected).toContainText("1,830.2 m/s");

  // The assumptions are one click away, with the full model card behind them.
  await selected.getByRole("button", { name: "ⓘ Model" }).click();
  const dialog = page.getByRole("dialog", { name: "Model and assumptions" });
  await expect(dialog).toContainText("Impulsive burns");
  await expect(dialog.getByRole("link", { name: /Full model card/ })).toHaveAttribute("href", "/model");
});

test("choosing a strategy animates it and records it in the URL", async ({ page }) => {
  await page.getByRole("radio", { name: "Separate plane change" }).check();

  await expect(page.getByTestId("selected-total")).toHaveText("5,406.2 m/s");
  await expect(page.getByTestId("selected-strategy")).toContainText("1,513.7 m/s");
  await expect(page.getByTestId("phase")).toContainText(/Coast 1 of 1|Arrived/);
  await expect(page).toHaveURL(/sel=plane-separate/);
  const first = await page.getByTestId("sim-elapsed").innerText();
  await expect(page.getByTestId("sim-elapsed")).not.toHaveText(first);
});

test("scenario changes recompute, and invalid inputs show the API's explanation", async ({ page }) => {
  const altitude = page.getByLabel("Altitude").first();
  await altitude.fill("90");
  await expect(page.getByRole("alert").filter({ hasText: "100 km" })).toBeVisible();

  await altitude.fill("300");
  await page.getByLabel("Bi-elliptic r_b, from Earth's center").fill("30000");
  await expect(page.locator("#rb-error")).toContainText("at least the larger orbit radius");

  await page.getByRole("button", { name: "LEO → lunar distance" }).click();
  await expect(page.getByTestId("comparison").getByRole("row", { name: /Bi-elliptic/ })).toContainText("3,803.9 m/s");
  await expect(page.getByTestId("selected-strategy")).toContainText(/saves 133 m\/s/);
  await expect(page).toHaveURL(/rb=768800/);
});

test("charts have table views that carry the same numbers", async ({ page }) => {
  const charts = page.getByRole("region", { name: "Trade-offs" });
  await charts.getByRole("button", { name: "Table" }).click();
  await expect(charts.getByRole("table")).toContainText("4,256.0 m/s");

  await charts.getByRole("tab", { name: "Bi-elliptic Δv vs r_b" }).click();
  await charts.getByRole("button", { name: "Table" }).click();
  await expect(charts.getByRole("table").locator("tbody tr")).toHaveCount(64);
});

test("the model card page lists constants and validity limits", async ({ page }) => {
  await page.getByRole("link", { name: "Model", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Model card" })).toBeVisible();
  await expect(page.getByRole("cell", { name: "μ⊕" })).toBeVisible();
  await expect(page.getByText("outside_earth_soi")).toBeVisible();
});
