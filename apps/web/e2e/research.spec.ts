import { makePdf } from "./pdf";
import { expect, test } from "@playwright/test";

test("the Data page lists each source with its published rules", async ({ page }) => {
  await page.goto("/data");
  await expect(page.getByRole("heading", { name: "Data", level: 1 })).toBeVisible();
  const cards = page.getByTestId("source-card");
  await expect(cards).toHaveCount(4);
  const celestrak = page.getByRole("region", { name: "CelesTrak" });
  await expect(celestrak).toContainText("A URL fetched less than 2 h ago is served from the local copy.");
  await expect(celestrak).toContainText("HTTP 301, 403, 404 is not retried for 2 h.");
  await expect(page.getByRole("region", { name: "arXiv" })).toContainText("At most one request every 3 s.");
  // Either the log of earlier downloads or the empty state; never an error.
  await expect(page.getByTestId("download-log").or(page.getByTestId("empty-log"))).toBeVisible();
});

test("a satellite page explains what it needs before it can predict", async ({ page }) => {
  await page.goto("/satellites/25544");
  await expect(page.getByRole("alert").filter({ hasText: "no element set" })).toContainText(
    "There is no element set for 25544 in the catalog",
  );
  await page.getByRole("link", { name: "← Data" }).click();
  await expect(page.getByRole("heading", { name: "Data", level: 1 })).toBeVisible();
});

test("the satellite catalog offers CelesTrak's groups and explains what a download is", async ({ page }) => {
  await page.goto("/data");
  const catalog = page.getByRole("region", { name: "Satellite catalog" });
  const picker = catalog.getByRole("combobox", { name: "CelesTrak group" });
  await expect(picker).toHaveValue("active"); // nothing downloaded in a fresh data directory
  await expect(picker.locator("optgroup")).toHaveCount(6);
  await expect(catalog.getByTestId("no-snapshot")).toContainText("No snapshot of Active satellites yet");
  await expect(catalog.getByRole("button", { name: "Download" })).toBeEnabled();
  await expect(catalog).toContainText("ORBITAL downloads a group at most once per update");
  await picker.selectOption("gps-ops");
  await expect(catalog.getByTestId("no-snapshot")).toContainText("No snapshot of GPS operational yet");
});

test("a PDF added in the browser can be found, annotated, exported and removed", async ({ page }) => {
  const title = `Low Thrust Spiral Transfers ${Date.now()}`;
  const marker = `spiralmarker${Date.now()}`;
  await page.goto("/library");
  await page.getByRole("button", { name: "Add papers" }).first().click();
  await page.getByLabel("Choose PDF files").setInputFiles({
    name: "spiral.pdf",
    mimeType: "application/pdf",
    buffer: makePdf(title, [
      `Continuous low thrust raises the orbit along a slow spiral (${marker}).`,
      "The total delta-v approaches the difference of the circular speeds.",
    ]),
  });
  await expect(page.getByTestId("import-outcomes")).toContainText("spiral.pdf: added: text extracted from 1 page");

  await page.getByRole("searchbox", { name: "Search the library" }).fill(`"slow spiral" ${marker}`);
  const result = page.getByTestId("library-result").filter({ hasText: title });
  await expect(result).toHaveCount(1);
  await expect(result.locator("mark").first()).toBeVisible();
  await result.getByRole("button", { name: title }).click();

  const detail = page.getByTestId("paper-detail");
  await expect(detail).toContainText("Ada Tester");
  await expect(detail).toContainText("Full text indexed (from the PDF)");
  await detail.getByRole("textbox", { name: "Add a tag" }).fill("e2e");
  await detail.getByRole("button", { name: "Add", exact: true }).click();
  await expect(detail.getByRole("list", { name: "Tags" })).toContainText("e2e");
  await detail.getByRole("textbox", { name: "Notes" }).fill(`checked by ${marker}notes`);
  await detail.getByRole("button", { name: "Save notes" }).click();
  await expect(detail).toContainText("Saved");
  await expect(detail.getByRole("link", { name: "Open PDF" })).toHaveAttribute("href", /\/api\/v1\/library\/papers\/\d+\/pdf$/);

  const exported = await page.request.get(await page.getByRole("link", { name: "Export BibTeX" }).getAttribute("href") ?? "");
  expect(exported.headers()["content-disposition"]).toContain("orbital-library.bib");
  expect(await exported.text()).toContain(`{${title}}`);

  page.once("dialog", (dialog) => void dialog.accept());
  await detail.getByRole("button", { name: "Remove from library" }).click();
  await expect(page.getByTestId("paper-detail")).toHaveCount(0);
  await expect(page.getByTestId("library-result").filter({ hasText: title })).toHaveCount(0);
});

test("the navigation leads to the research pages", async ({ page }) => {
  await page.goto("/model");
  await page.getByRole("navigation", { name: "Sections" }).getByRole("link", { name: "Library" }).click();
  await expect(page).toHaveURL(/\/library$/);
  await page.getByRole("navigation", { name: "Sections" }).getByRole("link", { name: "Data" }).click();
  await expect(page).toHaveURL(/\/data$/);
});
