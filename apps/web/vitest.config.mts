// Vitest configuration committed for CI and fresh clones.
// (A local, untracked vitest.config.ts takes precedence if you have one.)
import { fileURLToPath } from 'node:url';
import { defineConfig } from 'vitest/config';

const r = (p: string) => fileURLToPath(new URL(p, import.meta.url));

export default defineConfig({
  resolve: {
    // Same aliases as tsconfig.json "paths"
    alias: [
      { find: /^@games$/, replacement: r('../game/index.ts') },
      { find: /^@games\//, replacement: r('../game/') },
      { find: /^@\//, replacement: r('./src/') },
    ],
  },
  esbuild: { jsx: 'automatic' },
  test: {
    environment: 'jsdom',
    include: ['src/**/*.test.{ts,tsx}'],
    // globals lets @testing-library/react unmount components after each test
    globals: true,
    // jsdom has no IndexedDB; the offline (Dexie) tests need an in-memory one
    setupFiles: ['fake-indexeddb/auto'],
  },
});
