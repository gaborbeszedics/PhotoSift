import { defineConfig } from "@playwright/test";

/**
 * End-to-end configuration (ADR-0006): boots the demo backend and a preview
 * server for the production build, then runs the journey suite in web/e2e.
 */
export default defineConfig({
  testDir: "./e2e",
  timeout: 30_000,
  retries: process.env.CI ? 1 : 0,
  // Spec files share one demo backend whose first-run setup is not
  // concurrency-safe; run everything in a single worker.
  workers: 1,
  reporter: [["list"]],
  use: {
    baseURL: "http://127.0.0.1:4173",
    trace: "retain-on-failure",
  },
  webServer: [
    {
      command: "node e2e/start-backend.mjs",
      url: "http://127.0.0.1:8715/api/health",
      reuseExistingServer: !process.env.CI,
      timeout: 30_000,
    },
    {
      // Explicit IPv4 host: on some systems vite defaults to an IPv6-only
      // bind, which the 127.0.0.1 readiness probe below cannot reach.
      command: "npm run build && npx vite preview --port 4173 --strictPort --host 127.0.0.1",
      url: "http://127.0.0.1:4173",
      reuseExistingServer: !process.env.CI,
      timeout: 120_000,
    },
  ],
});