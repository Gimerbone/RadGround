import { svelte } from '@sveltejs/vite-plugin-svelte';
import { defineConfig } from 'vitest/config';
import tauri from './src-tauri/tauri.conf.json' with { type: 'json' };

// `npm run preview` serves the production build with the same CSP as the desktop window.
const csp = Object.entries(tauri.app.security.csp)
  .map(([directive, sources]) => `${directive} ${sources}`)
  .join('; ');

export default defineConfig({
  plugins: [svelte()],
  clearScreen: false,
  server: {
    host: '127.0.0.1',
    port: 1420,
    strictPort: true,
    watch: { ignored: ['**/src-tauri/**'] },
  },
  preview: {
    host: '127.0.0.1',
    port: 1420, // the only browser origin the service accepts, see API.md
    strictPort: true,
    headers: { 'Content-Security-Policy': csp },
  },
  // assetsInlineLimit 0: no data: URLs, so the CSP does not have to allow them.
  build: { target: 'chrome111', assetsInlineLimit: 0 },
  test: { include: ['tests/**/*.test.ts'] },
});
