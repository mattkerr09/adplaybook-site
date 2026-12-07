import { defineConfig } from '@playwright/test';

const desktop = { width: 1280, height: 800 };
const phone = { width: 375, height: 812 };

export default defineConfig({
  testDir: '.',
  testMatch: '*.spec.mjs',
  globalSetup: './global-setup.mjs',
  timeout: 60_000,
  reporter: 'list',
  use: {
    browserName: 'chromium',
    deviceScaleFactor: 1,
    serviceWorkers: 'block',
    launchOptions: { args: ['--mute-audio'] },
  },
  projects: [
    { name: 'desktop-light', use: { viewport: desktop, colorScheme: 'light' } },
    { name: 'desktop-dark', use: { viewport: desktop, colorScheme: 'dark' } },
    { name: 'phone-light', use: { viewport: phone, colorScheme: 'light', hasTouch: true } },
    {
      name: 'phone-dark',
      // Playwright 1.62 applies reducedMotion only through contextOptions; the spec reads use.reducedMotion.
      use: { viewport: phone, colorScheme: 'dark', hasTouch: true, reducedMotion: 'reduce', contextOptions: { reducedMotion: 'reduce' } },
    },
    { name: 'zoom-200', use: { viewport: { width: 640, height: 400 }, colorScheme: 'light' } },
  ],
});
