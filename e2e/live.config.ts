import { defineConfig } from '@playwright/test'
import base from './base.config'

// The site in production, read only: the weekly accessibility digest
// (live/axe.spec.ts, .github/workflows/axe-weekly.yml). LIVE_URL points it
// elsewhere, a preview for instance.
export default defineConfig(base, {
  testDir: './live',
  outputDir: './.cache/live-results',
  retries: 0, // one pass over every page; a retry would run them all again
  reporter: [['list']],
  use: { baseURL: process.env.LIVE_URL ?? 'https://plusfraisautravail.beta.gouv.fr' },
})
