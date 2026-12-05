import path from 'node:path'
import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// Built into ../frontend/app and served by FastAPI at /app/, so judges need Python only (no Node).
// `npm run dev` proxies /api to a local Equiva server (EQUIVA_API, default the dev server on :8010).
export default defineConfig({
  base: '/app/',
  plugins: [react(), tailwindcss()],
  resolve: { alias: { '@': path.resolve(import.meta.dirname, './src') } },
  build: { outDir: '../frontend/app', emptyOutDir: true, chunkSizeWarningLimit: 900 },
  server: { proxy: { '/api': process.env.EQUIVA_API || 'http://127.0.0.1:8010' } },
})
