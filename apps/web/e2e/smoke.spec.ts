import { expect, test } from "@playwright/test";

test("the shell shows the live API version through the proxy", async ({ page, request }) => {
  const health = await request.get("/api/health");
  expect(health.ok()).toBe(true);
  const { version, native_core } = (await health.json()) as { version: string; native_core: boolean };
  expect(native_core).toBe(true);

  await page.goto("/status");

  await expect(page.getByRole("heading", { name: "Systems check" })).toBeVisible();
  await expect(page.getByTestId("api-link-status")).toHaveText(/online/i);
  await expect(page.getByTestId("api-version")).toHaveText(version);
  await expect(page.getByText("native core operational")).toBeVisible();
  await expect(page.getByRole("status")).toContainText(`v${version}`);
});

test("the proxy only forwards API paths", async ({ request }) => {
  expect((await request.get("/api/docs")).status()).toBe(404);
  expect((await request.get("/api/v1/../docs")).status()).toBe(404);
});
