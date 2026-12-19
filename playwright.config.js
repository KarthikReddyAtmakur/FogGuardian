import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "tests",
  workers: 1,
  timeout: 45000,
  globalSetup: "./tests/server.js",
  use: { reducedMotion: "reduce" },
});
