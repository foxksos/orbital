import AxeBuilder from "@axe-core/playwright";
import { expect, type Page, test } from "@playwright/test";
import { serveCatalog } from "./catalog";

/** WCAG 2.2 A and AA, as far as a machine can tell, on every page. */
async function expectAccessible(page: Page) {
  const { violations } = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa", "best-practice"])
    .analyze();
  expect(
    violations.map((v) => `${v.id} (${v.impact}): ${v.help}\n    ${v.nodes.map((n) => n.target.join(" ")).join("\n    ")}`),
  ).toEqual([]);
}

/** WCAG 1.4.10 (reflow), which axe cannot see. Tables may scroll inside their own box. */
async function expectNoSidewaysScroll(page: Page, name: string) {
  const wide = await page.evaluate(() => {
    const main = document.querySelector("main")!;
    if (document.documentElement.scrollWidth <= innerWidth && main.scrollWidth <= main.clientWidth) return [];
    return [...main.querySelectorAll("*")]
      .filter((e) => e.getBoundingClientRect().right > innerWidth + 1)
      .slice(0, 6)
      .map((e) => `${e.tagName}.${e.getAttribute("class")} ${Math.round(e.getBoundingClientRect().right)}`);
  });
  expect.soft(wide, name).toEqual([]);
}

const PAGES: [path: string, ready: string | RegExp][] = [
  ["/", "Satellites"],
  ["/transfer", "Hohmann"],
  ["/model", "Constants"],
  ["/data", "CelesTrak publishes new data"],
  ["/library", /library/i],
  ["/status", "aerospace-mcp"],
  ["/satellites/25544", "There is no element set"],
];

for (const [path, ready] of PAGES) {
  test(`${path} has no accessibility violations`, async ({ page }) => {
    await page.goto(path);
    await expect(page.getByRole("main").getByText(ready).first()).toBeVisible();
    await expectAccessible(page);
  });
}

test("the population charts and the report form have no accessibility violations", async ({ page }) => {
  await serveCatalog(page);
  await page.goto("/data");
  await page.getByRole("button", { name: "Population" }).click();
  await expect(page.getByTestId("scatter-chart")).toBeVisible();
  await page.getByRole("button", { name: "Create a report" }).click();
  await expectAccessible(page);
});

test("the keyboard can skip the navigation", async ({ page }) => {
  await page.goto("/model");
  await page.keyboard.press("Tab");
  await expect(page.getByRole("link", { name: "Skip to content" })).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("main")).toBeFocused();
});

test("every page fits a phone without scrolling sideways", async ({ page }) => {
  await serveCatalog(page);
  await page.setViewportSize({ width: 360, height: 740 });
  for (const [path, ready] of PAGES) {
    if (path === "/data") continue; // below, with its charts
    await page.goto(path);
    await expect(page.getByRole("main").getByText(ready).first()).toBeAttached();
    await expectNoSidewaysScroll(page, path);
  }
  await page.goto("/data");
  await page.getByRole("button", { name: "Population" }).click();
  await expect(page.getByTestId("scatter-chart")).toBeVisible();
  await expectNoSidewaysScroll(page, "/data population");
});
