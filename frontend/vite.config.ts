import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// Backend target is configurable so the UI can be pointed at a non-default backend port
// (e.g. VITE_API_TARGET=http://127.0.0.1:8011 npm run dev). Defaults to the documented 8010.
const apiTarget = process.env.VITE_API_TARGET || 'http://127.0.0.1:8010'
const devPort = Number(process.env.VITE_PORT || 5175)

export default defineConfig({
  plugins: [react()],
  server: {
    port: devPort,
    proxy: {
      '/api': { target: apiTarget, changeOrigin: true },
      '/figures': { target: apiTarget, changeOrigin: true },
    },
  },
})
