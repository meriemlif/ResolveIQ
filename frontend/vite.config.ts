import tailwind from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vitest/config'

export default defineConfig({
  plugins: [react(), tailwind()],
  server: { port: 15173, proxy: { '/api': 'http://127.0.0.1:18600' } },
  // ECharts est chargé à part : les pages sans graphique restent légères.
  build: { chunkSizeWarningLimit: 700 },
  test: { environment: 'jsdom', globals: true, setupFiles: './src/test-setup.ts', testTimeout: 20_000 },
})
