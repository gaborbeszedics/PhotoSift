import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// Dev proxy target: the local backend API. The production port is decided in
// Phase 4 (SPK packaging); see open question Q10.
const API_TARGET = process.env.SPMANAGER_API ?? "http://127.0.0.1:8715";

export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      "/api": { target: API_TARGET, changeOrigin: true },
    },
  },
  preview: {
    // `vite preview` (used by Playwright E2E) needs the same API proxy.
    proxy: {
      "/api": { target: API_TARGET, changeOrigin: true },
    },
  },
  build: {
    outDir: "dist",
    sourcemap: true,
  },
  test: {
    environment: "node",
    include: ["src/**/*.test.ts"],
  },
});
