import { fileURLToPath } from 'node:url'

import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) },
  },
  server: {
    port: 5173,
    // Fail instead of moving to another port: Keycloak's redirect URIs and the
    // API's CORS policy both expect exactly http://localhost:5173.
    strictPort: true,
    // Used while VITE_API_BASE_URL is empty.
    proxy: {
      '/api': { target: 'http://localhost:8000', changeOrigin: true },
    },
  },
  build: {
    sourcemap: false,
    rollupOptions: {
      output: {
        // Changes rarely, so browsers can keep it between deployments.
        manualChunks: { mantine: ['@mantine/core', '@mantine/hooks', '@mantine/notifications'] },
      },
    },
  },
})
