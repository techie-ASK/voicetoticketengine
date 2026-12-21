import { defineConfig } from 'vitest/config'
import react from '@vitejs/plugin-react'
import tailwind from '@tailwindcss/vite'

export default defineConfig({
  plugins: [react(), tailwind()],
  server: {
    host: '127.0.0.1',
    port: 5173,
    strictPort: true,
    proxy: {
      '/api': process.env.VTT_PROXY_URL ?? 'http://127.0.0.1:8000',
      '/health': process.env.VTT_PROXY_URL ?? 'http://127.0.0.1:8000',
      '/openapi.json': process.env.VTT_PROXY_URL ?? 'http://127.0.0.1:8000',
    },
  },
  test: { include: ['src/**/*.test.ts'] },
})
