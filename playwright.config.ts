import { defineConfig } from "@playwright/test";

// Browser tests run against tests/e2e/serve.py: a temporary database and a scripted pipeline.
export default defineConfig({
  testDir: "tests/e2e",
  timeout: 30_000,
  fullyParallel: false,
  workers: 1,
  use: {
    baseURL: "http://127.0.0.1:8765",
    // Use an installed Chrome locally; CI installs Playwright's Chromium instead.
    ...(process.env.CI ? {} : { channel: "chrome" }),
  },
  webServer: {
    command: "uv run python tests/e2e/serve.py 8765",
    url: "http://127.0.0.1:8765/api/status",
    reuseExistingServer: false,
    timeout: 60_000,
    // every browser request shares one client address, so the rate limit would trip across the suite
    env: { ...process.env, GROUNDWORK_RATE_LIMIT: "0" } as Record<string, string>,
  },
});
