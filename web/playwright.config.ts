import { defineConfig } from "@playwright/test";

const port = 3200;

export default defineConfig({
  testDir: "tests",
  outputDir: "../.cache/playwright-results",
  forbidOnly: !!process.env.CI,
  workers: 3,
  reporter: "list",
  use: {
    baseURL: `http://127.0.0.1:${port}`,
    // Draws 3D without a graphics card, as on GitHub.
    launchOptions: { args: ["--use-angle=swiftshader", "--enable-unsafe-swiftshader"] },
  },
  projects: [
    { name: "laptop", use: { viewport: { width: 1440, height: 900 } } },
    {
      name: "phone",
      use: { viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true },
    },
  ],
  webServer: {
    command: `npx next start -p ${port} -H 127.0.0.1`,
    url: `http://127.0.0.1:${port}`,
  },
});
