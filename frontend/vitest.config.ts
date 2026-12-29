import { defineConfig, mergeConfig } from 'vitest/config'

import viteConfig from './vite.config'

export default mergeConfig(
  viteConfig,
  defineConfig({
    test: {
      environment: 'jsdom',
      setupFiles: ['./src/test/setup.ts'],
      css: false,
      restoreMocks: true,
      // Fixed, so that a local .env file cannot change the results.
      env: {
        VITE_API_BASE_URL: '',
        VITE_OIDC_ISSUER: 'https://issuer.test',
        VITE_OIDC_CLIENT_ID: 'odie-test',
        VITE_OIDC_REDIRECT_URI: 'http://localhost:3000/callback',
      },
    },
  }),
)
