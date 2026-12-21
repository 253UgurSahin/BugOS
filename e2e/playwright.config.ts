// Playwright for the BugOS website (website/). No accounts, so no sign-in setup project.
// Start the site first, from the repo root:  python3 -m http.server 8080 --directory website
// The suite, from e2e/:  FORGE_BASE_URL=http://localhost:8080 npx playwright test --project=chromium
// The walk (only exists when FORGE_ROUND is set, so a suite run never writes over walk.json):
//   FORGE_BASE_URL=http://localhost:8080 FORGE_INIT_SCRIPT=forge-work/test/theme.js FORGE_ROUND=r1 \
//     npx playwright test --project=walk
import { defineConfig } from '@playwright/test';
import { existsSync } from 'node:fs';

// The preinstalled Chromium can be an older revision than the one this Playwright version expects:
// use it directly when it is there (or when PW_CHROMIUM points at another binary).
const CHROMIUM = process.env.PW_CHROMIUM || '/opt/pw-browsers/chromium';
const launchOptions = existsSync(CHROMIUM) ? { executablePath: CHROMIUM } : {};

export default defineConfig({
  workers: 1,
  reporter: [['list']],
  use: {
    baseURL: process.env.FORGE_BASE_URL || 'http://localhost:8080',
    viewport: { width: 1440, height: 900 },
    launchOptions,
  },
  projects: [
    { name: 'chromium', testMatch: /\.spec\.ts$/, testIgnore: /walk\.spec\.ts$/ },
    ...(process.env.FORGE_ROUND ? [{ name: 'walk', testMatch: /walk\.spec\.ts$/ }] : []),
  ],
});
