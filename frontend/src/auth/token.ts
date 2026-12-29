import { getStoredGuestSession, isGuestSessionValid } from './guest'

let oidcTokenProvider: (() => string | null) | null = null
let onUnauthorized: (() => void) | null = null

/** Set by the AuthProvider, so that the API client does not depend on React. */
export function setOidcTokenProvider(provider: (() => string | null) | null): void {
  oidcTokenProvider = provider
}

/** Set what happens when the API rejects the token of a signed-in user. */
export function setOnUnauthorized(callback: (() => void) | null): void {
  onUnauthorized = callback
}

export function notifyUnauthorized(): void {
  onUnauthorized?.()
}

/** Return the token for API requests. A signed-in user takes precedence over a guest. */
export function getAuthTokenSync(): { token: string | null; isGuest: boolean } {
  const oidcToken = oidcTokenProvider?.()
  if (oidcToken) return { token: oidcToken, isGuest: false }
  const guest = getStoredGuestSession()
  if (guest && isGuestSessionValid(guest)) return { token: guest.token, isGuest: true }
  return { token: null, isGuest: false }
}
