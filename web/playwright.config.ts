import { defineConfig } from '@playwright/test';
import { readFileSync } from 'node:fs';

const config = JSON.parse(readFileSync('../.context/local/settings.json', 'utf8'));
export default defineConfig({
  testDir: './tests',
  workers: 1,
  retries: 0,
  reporter: 'list',
  use: { baseURL: config.app_origin, ignoreHTTPSErrors: false },
});
