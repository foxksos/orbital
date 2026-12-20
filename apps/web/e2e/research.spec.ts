import { expect, test } from "@playwright/test";

test("the Data page lists each source with its published rules", async ({ page }) => {
  await page.goto("/data");
  await expect(page.getByRole("heading", { name: "Data", level: 1 })).toBeVisible();
  const cards = page.getByTestId("source-card");
  await expect(cards).toHaveCount(3);
  const celestrak = page.getByRole("region", { name: "CelesTrak" });
  await expect(celestrak).toContainText("A URL fetched less than 2 h ago is served from the local copy.");
  await expect(celestrak).toContainText("HTTP 301, 403, 404 is not retried for 2 h.");
  await expect(page.getByRole("region", { name: "arXiv" })).toContainText("At most one request every 3 s.");
  // Either the log of earlier downloads or the empty state; never an error.
  await expect(page.getByTestId("download-log").or(page.getByTestId("empty-log"))).toBeVisible();
});

test("the Library page reports local storage and what R1 brings", async ({ page }) => {
  await page.goto("/library");
  await expect(page.getByTestId("library-empty")).toContainText("The library is empty");
  await expect(page.getByTestId("library-storage")).toContainText("Local storage is ready");
});

test("the navigation leads to the research pages", async ({ page }) => {
  await page.goto("/model");
  await page.getByRole("navigation", { name: "Sections" }).getByRole("link", { name: "Library" }).click();
  await expect(page).toHaveURL(/\/library$/);
  await page.getByRole("navigation", { name: "Sections" }).getByRole("link", { name: "Data" }).click();
  await expect(page).toHaveURL(/\/data$/);
});
