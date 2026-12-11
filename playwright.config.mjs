// Browser tests of the web application (npm run test:e2e).
//
// They start the application on port 8765 with the Python of the active
// environment (activate .venv first, or set PYTHON to its interpreter) and
// need the Data Warehouse built by `python -m etl.run_pipeline`. Install the
// browser once with `npx playwright install chromium`.

import { defineConfig, devices } from "@playwright/test";

const PORT = 8765;

export default defineConfig({
  testDir: "tests/e2e",
  timeout: 90_000,
  expect: { timeout: 20_000 },
  fullyParallel: false,
  workers: 1,
  reporter: [["list"]],
  use: {
    baseURL: `http://127.0.0.1:${PORT}`,
    trace: "off",
  },
  projects: [
    { name: "desktop", use: { ...devices["Desktop Chrome"], viewport: { width: 1440, height: 900 } } },
    { name: "phone", use: { ...devices["Pixel 7"] } },
  ],
  webServer: {
    command: `${process.env.PYTHON || "python"} -m app --port ${PORT}`,
    url: `http://127.0.0.1:${PORT}/api/overview`,
    timeout: 180_000,
    reuseExistingServer: !process.env.CI,
  },
});
