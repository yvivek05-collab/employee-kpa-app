import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";
import pkg from "./package.json";
// Shown in the footer: package version plus the build date, e.g. 1.5.0 · 2026-11-14.
const appVersion = `${pkg.version} · ${new Date().toISOString().slice(0, 10)}`;
export default defineConfig({
  plugins: [react()],
  define: { __APP_VERSION__: JSON.stringify(appVersion) },
  // Pages are code-split in App.tsx; the remaining entry chunk is the framework plus the shell.
  build: { chunkSizeWarningLimit: 800 },
  server: {
    proxy: {
      "/api": process.env.API_PROXY_URL || "http://127.0.0.1:8000",
      "/health": process.env.API_PROXY_URL || "http://127.0.0.1:8000",
    },
  },
  test: {
    environment: "jsdom",
    // Multi-step MUI form tests take 3-6 s on a busy machine; the 5 s default made them flaky.
    testTimeout: 20000,
    setupFiles: ["./tests/setup.ts"],
    include: ["tests/**/*.test.tsx"],
  },
});
