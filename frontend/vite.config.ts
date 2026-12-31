import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

const BACKEND_URL = 'http://127.0.0.1:8000'
const DEMO_BASE = '/PredictLock/'

export default defineConfig(({ mode }) => ({
  base: mode === 'demo' ? DEMO_BASE : '/',
  publicDir: mode === 'demo' ? 'demo' : 'public',
  plugins: [react()],
  server: {
    port: 5173,
    strictPort: true,
    proxy: {
      '/api': { target: BACKEND_URL, ws: true },
    },
  },
  build: {
    rolldownOptions: {
      output: {
        codeSplitting: {
          groups: [
            { name: 'zrender', test: /node_modules[\\/]zrender[\\/]/, priority: 3 },
            { name: 'echarts', test: /node_modules[\\/]echarts[\\/]/, priority: 2 },
            { name: 'vendor', test: /node_modules[\\/]/, priority: 1 },
          ],
        },
      },
    },
  },
}))
