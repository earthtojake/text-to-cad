import { cloudflareTest } from '@cloudflare/vitest-plugin';
import { defineConfig } from 'vitest/config';

// The Worker's entry (src/worker.mjs) in workerd, every binding of wrangler.jsonc local and in memory: no account and
// no network. PostHog's settings are placeholders, and PostHog and PyPI are answered by the tests' own fetch.
export default defineConfig({
  plugins: [
    cloudflareTest({
      wrangler: { configPath: './wrangler.jsonc' },
      remoteBindings: false,
      miniflare: {
        bindings: {
          POSTHOG_REGION: 'us',
          POSTHOG_PROJECT_KEY: 'phc_test',
          POSTHOG_PERSONAL_KEY: 'phx_test',
          POSTHOG_PROJECT_ID: '1',
        },
      },
    }),
  ],
  test: { include: ['test/**/*.test.mjs'] },
});
