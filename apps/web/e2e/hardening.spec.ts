import { expect, test } from "@playwright/test";

/** Script a page may send, compressed, in kB. Raise a budget only for a feature worth it. */
const BUDGETS_KB: Record<string, number> = {
  "/": 500,
  "/transfer": 500,
  "/data": 220,
  "/satellites/25544": 240,
  "/library": 220,
  "/model": 210,
};

for (const [path, budget] of Object.entries(BUDGETS_KB)) {
  test(`${path} stays within its script budget and its content policy`, async ({ page }) => {
    const problems: string[] = [];
    page.on("console", (m) => {
      if (/Content Security Policy/i.test(m.text())) problems.push(m.text());
    });
    page.on("pageerror", (e) => problems.push(String(e)));
    const response = await page.goto(path, { waitUntil: "networkidle" });
    const bytes = await page.evaluate(() =>
      (performance.getEntriesByType("resource") as PerformanceResourceTiming[])
        .filter((r) => new URL(r.name).pathname.endsWith(".js"))
        .reduce((sum, r) => sum + r.encodedBodySize, 0),
    );
    expect(response!.headers()["content-security-policy"]).toContain("default-src 'self'");
    expect(response!.headers()["x-content-type-options"]).toBe("nosniff");
    expect(problems).toEqual([]);
    expect(bytes).toBeGreaterThan(50_000); // it did measure something
    expect(bytes / 1000).toBeLessThan(budget);
  });
}

test("the browser can put a group on schedule", async ({ page }) => {
  await page.goto("/data");
  const put = page.waitForResponse((r) => r.request().method() === "PUT");
  await page.getByRole("checkbox", { name: "Refresh on schedule" }).click();
  expect((await put).status()).toBe(200);
  await expect(page.getByRole("checkbox", { name: "Refresh on schedule" })).toBeChecked();
  await page.getByRole("checkbox", { name: "Refresh on schedule" }).click();
  await expect(page.getByRole("checkbox", { name: "Refresh on schedule" })).not.toBeChecked();
});
