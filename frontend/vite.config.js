import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

/**
 * Vite configuration.
 *
 * Decision: no `server.proxy` is configured. The API base URL is supplied
 * exclusively through `VITE_API_BASE_URL` (see .env.example), which keeps dev
 * and production behaviour identical and avoids a hidden second source of
 * truth for the backend origin. Consequence: the backend must allow the
 * frontend origin through CORS (documented in docs/api/API_CONTRACT.md).
 */
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    open: false,
  },
  build: {
    outDir: 'dist',
    sourcemap: true,
  },
});
