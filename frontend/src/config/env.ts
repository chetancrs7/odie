import { logger } from '@/logger'

export type AppEnv = {
  /** Empty in development, where the dev server passes /api on to the backend. */
  apiBaseUrl: string
  oidcIssuer: string
  oidcClientId: string
  oidcRedirectUri: string
  oidcPostLogoutRedirectUri: string
  oidcScope: string
  oidcAudience: string
  /** False if sign-in is not set up. Then only guest mode works. */
  oidcConfigured: boolean
  appVersion: string
  isDev: boolean
}

/** Check and convert the settings. Throws if a production build lacks a required one. */
export function parseEnv(raw: Record<string, unknown>, { isDev }: { isDev: boolean }): AppEnv {
  const read = (name: string, fallback = ''): string => {
    const value = raw[name]
    return (typeof value === 'string' && value.trim()) || fallback
  }

  const required = ['VITE_OIDC_ISSUER', 'VITE_OIDC_CLIENT_ID', 'VITE_OIDC_REDIRECT_URI']
  const missingOidc = required.filter((name) => !read(name))
  const missing = [...(read('VITE_API_BASE_URL') ? [] : ['VITE_API_BASE_URL']), ...missingOidc]
  if (!isDev && missing.length > 0) {
    throw new Error(`Missing settings for production: ${missing.join(', ')}`)
  }
  if (missingOidc.length > 0) {
    logger.warn(`Only guest mode works, because these are not set: ${missingOidc.join(', ')}`)
  }

  const oidcRedirectUri = read('VITE_OIDC_REDIRECT_URI')
  return {
    apiBaseUrl: read('VITE_API_BASE_URL').replace(/\/+$/, ''),
    oidcIssuer: read('VITE_OIDC_ISSUER'),
    oidcClientId: read('VITE_OIDC_CLIENT_ID'),
    oidcRedirectUri,
    oidcPostLogoutRedirectUri: read('VITE_OIDC_POST_LOGOUT_REDIRECT_URI', oidcRedirectUri),
    oidcScope: read('VITE_OIDC_SCOPE', 'openid profile email'),
    oidcAudience: read('VITE_OIDC_AUDIENCE'),
    oidcConfigured: missingOidc.length === 0,
    appVersion: read('VITE_APP_VERSION', '0.1.0'),
    isDev,
  }
}

export const env = parseEnv(import.meta.env, { isDev: import.meta.env.DEV })
