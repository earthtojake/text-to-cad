import { defineConfig } from 'vitest/config';
export default defineConfig({
  esbuild: { jsx: 'automatic' },
  // A test that mounts a whole viewer (Board, Robot, FileViewer) renders hundreds of jsdom nodes and
  // several Radix popups; on Windows that passes 5 s, the default, and times out on a slower machine
  // while the same test passes on CI's Linux runner. The timeout is a hang guard, not a speed budget:
  // 20 s still fails a test that never settles, and no test here waits on a fixed sleep.
  test: {
    include: ['src/**/*.test.ts', 'src/**/*.test.tsx'],
    environment: 'jsdom',
    globals: true,
    testTimeout: 20000,
    setupFiles: ['scripts/vitestSetup.ts'],
  },
});
