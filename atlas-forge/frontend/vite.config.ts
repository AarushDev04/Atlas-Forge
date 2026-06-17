import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

/**
 * Dev-server proxy: forwards /api/* to the FastAPI backend on port 8080.
 * In production, place the frontend and API behind a single reverse proxy
 * (nginx / Caddy / Traefik) so both share the same origin — no CORS needed.
 *
 * Never call the backend URL directly from browser code.
 * All API calls use relative paths (/api/v1/...).
 */
export default defineConfig({
  plugins: [react()],
  server: {
    host: '0.0.0.0',
    port: 5173,
    proxy: {
      '/api': {
        target: 'http://localhost:8080',
        changeOrigin: true,
        secure: false,
      },
    },
  },
});
