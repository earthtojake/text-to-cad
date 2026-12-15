import { defineConfig } from "vitest/config";

// The opt-in live smoke test: `npm run test:live`. It reaches real vendors, so it is not in `npm test` or in CI.
export default defineConfig({
  test: {
    include: ["test/live/**/*.live.ts"],
    // One browser quote can take a few minutes, and they run one after another.
    testTimeout: 10 * 60_000,
    hookTimeout: 60_000,
    fileParallelism: false,
  },
});
