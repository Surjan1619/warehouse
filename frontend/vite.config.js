import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// Requests to /api go on to the backend (with /api cut off). Then a phone on the
// local network opens only this server: the backend port stays closed and CORS
// sees the same origin. Used when VITE_API_URL=/api (see docker-compose.yml);
// inside Docker the backend is http://backend:8000.
const apiTarget = process.env.API_PROXY_TARGET || 'http://localhost:8000'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      '/api': {
        target: apiTarget,
        changeOrigin: true,
        rewrite: (path) => path.replace(/^\/api/, ''),
      },
    },
  },
})
