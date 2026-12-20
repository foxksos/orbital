import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { defineConfig, devices } from "@playwright/test";

// Ports of their own, so a running dev server (8000/3000) is never reused.
const API_PORT = 8100;
const WEB_PORT = 3100;
const isCI = Boolean(process.env.CI);
// A fresh data directory per run, so the tests never touch the developer's
// library (services/api/data). Set in the environment so the worker
// processes, which load this file again, reuse it instead of making another.
process.env.ORBITAL_E2E_DATA_DIR ??= mkdtempSync(path.join(tmpdir(), "orbital-e2e-"));

/**
 * Smoke tests against the real stack: the FastAPI service (uv) and the built
 * Next.js app (`pnpm build` first), both started for the run on their own
 * ports, with an empty data directory.
 */
export default defineConfig({
  testDir: "./e2e",
  forbidOnly: isCI,
  retries: isCI ? 1 : 0,
  reporter: isCI ? [["github"], ["list"]] : "list",
  use: {
    baseURL: `http://127.0.0.1:${WEB_PORT}`,
    trace: "off",
  },
  projects: [
    {
      name: "chromium",
      use: {
        ...devices["Desktop Chrome"],
        // Headless runners have no GPU: render WebGL in software (SwiftShader).
        launchOptions: { args: ["--use-angle=swiftshader", "--enable-unsafe-swiftshader"] },
      },
    },
  ],
  webServer: [
    {
      command: `uv run uvicorn orbital.main:app --host 127.0.0.1 --port ${API_PORT}`,
      cwd: "../../services/api",
      url: `http://127.0.0.1:${API_PORT}/health`,
      reuseExistingServer: false,
      timeout: 120_000,
      // No scheduled downloads: the tests never contact a public source.
      env: { ORBITAL_DATA_DIR: process.env.ORBITAL_E2E_DATA_DIR, ORBITAL_AUTO_REFRESH: "0" },
    },
    {
      command: `pnpm exec next start --hostname 127.0.0.1 --port ${WEB_PORT}`,
      url: `http://127.0.0.1:${WEB_PORT}`,
      reuseExistingServer: false,
      timeout: 120_000,
      env: { ORBITAL_API_URL: `http://127.0.0.1:${API_PORT}` },
    },
  ],
});
