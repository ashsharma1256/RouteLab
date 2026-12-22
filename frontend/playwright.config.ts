import { defineConfig } from "@playwright/test";
const baseURL = "http://127.0.0.1:5173";
export default defineConfig({
  testDir: "./tests",
  fullyParallel: true,
  workers: 3,
  use: { baseURL, channel: "chrome" },
  webServer: {
    command: "npm run dev -- --host 127.0.0.1 --strictPort",
    url: baseURL,
    reuseExistingServer: true,
  },
});
