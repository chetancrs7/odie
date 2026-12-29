import { ApiError, networkError, readApiError } from '@/api/errors'
import type { GuestTokenResponse } from '@/api/types'
import { env } from '@/config/env'

const GUEST_STORAGE_KEY = 'odie.guest_token'
const TIMEOUT_MS = 60_000

export type GuestSession = {
  token: string
  subject: string
  /** Milliseconds since 1970 */
  expiresAt: number
}

const listeners = new Set<() => void>()
let cached: { raw: string | null; session: GuestSession | null } = { raw: null, session: null }
let pending: Promise<GuestSession> | null = null

function parseSession(raw: string | null): GuestSession | null {
  if (!raw) return null
  try {
    const value = JSON.parse(raw) as Partial<GuestSession> | null
    if (
      typeof value?.token === 'string' &&
      typeof value.subject === 'string' &&
      typeof value.expiresAt === 'number'
    ) {
      return { token: value.token, subject: value.subject, expiresAt: value.expiresAt }
    }
  } catch {
    // Not JSON, so not ours
  }
  return null
}

/**
 * Return the stored session, even an expired one. The client renews those.
 * The same content gives the same object, which React's useSyncExternalStore needs.
 */
export function getStoredGuestSession(): GuestSession | null {
  const raw = localStorage.getItem(GUEST_STORAGE_KEY)
  if (raw !== cached.raw) cached = { raw, session: parseSession(raw) }
  return cached.session
}

export function storeGuestSession(session: GuestSession): void {
  localStorage.setItem(GUEST_STORAGE_KEY, JSON.stringify(session))
  listeners.forEach((listener) => listener())
}

export function clearGuestSession(): void {
  localStorage.removeItem(GUEST_STORAGE_KEY)
  listeners.forEach((listener) => listener())
}

export function isGuestSessionValid(session: GuestSession | null): boolean {
  return session !== null && session.expiresAt > Date.now()
}

/** Call the listener when the session changes, in this tab or another one. */
export function subscribeToGuestSession(listener: () => void): () => void {
  listeners.add(listener)
  window.addEventListener('storage', listener)
  return () => {
    listeners.delete(listener)
    window.removeEventListener('storage', listener)
  }
}

// Uses fetch directly, because the API client depends on this file.
async function requestGuestSession(): Promise<GuestSession> {
  let response: Response
  try {
    response = await fetch(`${env.apiBaseUrl}/api/v1/guest-token`, {
      method: 'POST',
      signal: AbortSignal.timeout(TIMEOUT_MS),
    })
  } catch {
    throw networkError()
  }
  if (!response.ok) throw await readApiError(response)
  const body = (await response.json().catch(() => null)) as GuestTokenResponse | null
  if (!body?.access_token) {
    throw new ApiError(response.status, 'invalid_response', 'The API sent an unexpected answer.')
  }
  const session = {
    token: body.access_token,
    subject: body.subject,
    expiresAt: Date.now() + body.expires_in * 1000,
  }
  storeGuestSession(session)
  return session
}

/**
 * Get and store a new guest session. Calls at the same time share one request, because the API
 * only allows a few per hour.
 */
export function issueGuestToken(): Promise<GuestSession> {
  pending ??= requestGuestSession().finally(() => {
    pending = null
  })
  return pending
}

/** For the start of the app: someone who comes back after the session ended starts signed out. */
export function clearExpiredGuestSession(): void {
  const session = getStoredGuestSession()
  if (session && !isGuestSessionValid(session)) clearGuestSession()
}
