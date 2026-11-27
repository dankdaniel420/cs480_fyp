import { defineConfig, devices } from '@playwright/test'

// The built dashboard in a real browser, against the real stack: the gateway
// serves this bundle and the API from one origin, so nothing is mocked. Bring
// the stack up first (see e2e/stack.ts), then `npm run test:e2e`.
export default defineConfig({
  testDir: './e2e',
  use: {
    baseURL: process.env.E2E_GATEWAY_URL ?? 'http://localhost:8000',
    trace: 'retain-on-failure',
  },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'] } }],
})
