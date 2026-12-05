import { defineConfig, devices } from "@playwright/test";

// Day 12b: the demo scenarios clicked through on the real screens.
// Needs the API (localhost:8000) and a freshly seeded database. Locally, point
// E2E_BASE_URL at the running dev server (e.g. http://localhost:3001); in CI the built
// app is started on port 3000.
const baseURL = process.env.E2E_BASE_URL ?? "http://localhost:3000";

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false, // the tests share one database
  workers: 1,
  retries: 0, // a flaky test is a bug to fix, not to retry
  timeout: 60_000,
  expect: { timeout: 15_000 },
  reporter: process.env.CI ? [["list"], ["html", { open: "never" }]] : "list",
  use: { baseURL, trace: "retain-on-failure", viewport: { width: 1400, height: 1000 } },
  projects: [
    {
      name: "chromium",
      use: { ...devices["Desktop Chrome"], viewport: { width: 1400, height: 1000 } },
    },
  ],
  webServer: process.env.E2E_BASE_URL
    ? undefined
    : { command: "npm run start", url: baseURL, reuseExistingServer: true, timeout: 120_000 },
});
