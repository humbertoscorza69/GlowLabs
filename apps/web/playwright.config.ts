import { defineConfig } from "@playwright/test";

/**
 * End-to-end tests against a running local stack (scripts\start.ps1 -Migrate
 * -Seed). They drive installed browsers through Playwright "channels", so no
 * browser download is needed:
 *
 *   pnpm test:e2e                      # Microsoft Edge (Chromium)
 *   pnpm test:e2e --project=chrome     # Google Chrome
 *
 * Safari is not covered here: Playwright's WebKit build is not Safari, and
 * real Safari needs a Mac. See README "Browser compatibility".
 */
export default defineConfig({
  testDir: "./e2e",
  timeout: 60_000,
  workers: 1,
  retries: 0,
  reporter: [["list"]],
  use: {
    baseURL: `http://127.0.0.1:${process.env.GLOWLABS_WEB_PORT ?? "3100"}`,
    trace: "retain-on-failure",
  },
  projects: [
    { name: "edge", use: { channel: "msedge" } },
    { name: "chrome", use: { channel: "chrome" } },
  ],
});
