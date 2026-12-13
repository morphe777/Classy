import path from 'node:path';
import tailwindcss from '@tailwindcss/vite';
import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';

// Dev: `pnpm dev` serves the front on 4581 and sends /api and /images to Classy on 4580.
const api = `http://127.0.0.1:${process.env.CLASSY_PORT ?? '4580'}`;

export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: { alias: { '@': path.resolve(import.meta.dirname, './src') } },
  server: { host: '127.0.0.1', port: 4581, strictPort: true, proxy: { '/api': api, '/images': api } },
  build: { outDir: 'dist', sourcemap: false, assetsInlineLimit: 0 },
});
