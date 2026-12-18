import { defineConfig, devices } from "@playwright/test";

const API_PORT = 8000;
const WEB_PORT = 3000;
const isCI = Boolean(process.env.CI);

/**
 * Smoke tests against the real stack: the FastAPI service (uv) and the built
 * Next.js app (`pnpm build` first). Locally, already-running servers are reused.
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
      reuseExistingServer: !isCI,
      timeout: 120_000,
    },
    {
      command: `pnpm exec next start --hostname 127.0.0.1 --port ${WEB_PORT}`,
      url: `http://127.0.0.1:${WEB_PORT}`,
      reuseExistingServer: !isCI,
      timeout: 120_000,
      env: { ORBITAL_API_URL: `http://127.0.0.1:${API_PORT}` },
    },
  ],
});
