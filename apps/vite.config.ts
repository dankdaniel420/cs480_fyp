import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import { defineConfig } from 'vite'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    // Dev-only mirror of the container, where the gateway serves both the API
    // and the bundle from one origin: keeps /auth calls relative and cookie-based,
    // so the gateway never needs CORS in either environment.
    proxy: {
      '/auth': { target: process.env.VITE_API_URL ?? 'http://localhost:8000', changeOrigin: true },
      // Anchored: a bare '/me' prefix also matches the app's /metrics route.
      '^/me([/?]|$)': { target: process.env.VITE_API_URL ?? 'http://localhost:8000', changeOrigin: true },
      '^/admin([/?]|$)': { target: process.env.VITE_API_URL ?? 'http://localhost:8000', changeOrigin: true },
      '/api': { target: process.env.VITE_API_URL ?? 'http://localhost:8000', changeOrigin: true },
    },
  },
})
