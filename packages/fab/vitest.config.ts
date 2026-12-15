import { defineConfig } from "vitest/config";

export default defineConfig({
  test: {
    include: ["test/**/*.test.ts"],
    // Tests that start real Chrome need longer than the default five seconds.
    testTimeout: 90_000,
    hookTimeout: 30_000,
  },
});
