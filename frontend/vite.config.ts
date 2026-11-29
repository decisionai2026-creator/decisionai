import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

// In development the API runs on :8000; Vite forwards /api calls to it.
export default defineConfig({
  plugins: [react()],
  base: './', // relative paths: the build works on any host or sub-folder (the router uses #/ URLs)
  server: { port: 5173, proxy: { '/api': process.env.VITE_API_PROXY ?? 'http://localhost:8000' } },
});
