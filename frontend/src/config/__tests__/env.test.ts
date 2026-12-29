import { beforeEach, describe, expect, it, type MockInstance, vi } from 'vitest'

import { parseEnv } from '../env'

const VALID = {
  VITE_API_BASE_URL: 'https://api.test/',
  VITE_OIDC_ISSUER: 'https://tenant.auth0.test/',
  VITE_OIDC_CLIENT_ID: 'client',
  VITE_OIDC_REDIRECT_URI: 'https://odie.test/callback',
}

describe('parseEnv', () => {
  let warn: MockInstance<typeof console.warn>
  beforeEach(() => {
    warn = vi.spyOn(console, 'warn').mockImplementation(() => undefined)
  })

  it('returns the settings with defaults', () => {
    expect(parseEnv(VALID, { isDev: false })).toEqual({
      apiBaseUrl: 'https://api.test',
      // The slash is part of Auth0's issuer.
      oidcIssuer: 'https://tenant.auth0.test/',
      oidcClientId: 'client',
      oidcRedirectUri: 'https://odie.test/callback',
      oidcPostLogoutRedirectUri: 'https://odie.test/callback',
      oidcScope: 'openid profile email',
      oidcAudience: '',
      oidcConfigured: true,
      appVersion: '0.1.0',
      isDev: false,
    })
  })

  it.each(Object.keys(VALID))('requires %s in production', (name) => {
    expect(() => parseEnv({ ...VALID, [name]: ' ' }, { isDev: false })).toThrow(name)
  })

  it('only warns about missing sign-in settings in development', () => {
    const env = parseEnv({}, { isDev: true })
    expect(env.oidcConfigured).toBe(false)
    expect(warn).toHaveBeenCalledTimes(1)
  })

  it('allows an empty API address in development', () => {
    expect(parseEnv({ ...VALID, VITE_API_BASE_URL: '' }, { isDev: true }).apiBaseUrl).toBe('')
    expect(warn).not.toHaveBeenCalled()
  })
})
