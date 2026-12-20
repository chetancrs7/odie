import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    // Fail instead of moving to another port: Keycloak's redirect URIs and the
    // API's CORS policy both expect exactly http://localhost:5173.
    strictPort: true,
  },
})
