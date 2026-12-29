import {
  clearGuestSession,
  getStoredGuestSession,
  isGuestSessionValid,
  issueGuestToken,
} from '@/auth/guest'
import { getAuthTokenSync, notifyUnauthorized } from '@/auth/token'
import { env } from '@/config/env'

import { ApiError, networkError, readApiError } from './errors'

const DEFAULT_TIMEOUT_MS = 60_000

type QueryParams = Record<string, string | number | boolean | null | undefined>

export type FetchOptions = {
  method?: string
  body?: unknown
  query?: QueryParams
  signal?: AbortSignal
  /** False for endpoints that work without a token */
  auth?: boolean
  timeoutMs?: number
}

export function buildApiUrl(path: string, query: QueryParams = {}): string {
  const params = new URLSearchParams()
  for (const [name, value] of Object.entries(query)) {
    if (value !== null && value !== undefined) params.set(name, String(value))
  }
  const search = params.toString()
  return `${env.apiBaseUrl}${path}${search && `?${search}`}`
}

/**
 * Send a request with the caller's token. `send` must throw an ApiError if the API rejects it.
 *
 * A guest whose token has expired or is rejected gets a new one, once. The provider's library
 * renews the tokens of signed-in users.
 */
export async function withAuth<T>(send: (token: string) => Promise<T>): Promise<T> {
  let { token, isGuest } = getAuthTokenSync()
  let isNew = false
  if (!token) {
    if (!getStoredGuestSession()) throw new ApiError(401, 'unauthorized', 'Not signed in')
    token = (await issueGuestToken()).token
    isGuest = true
    isNew = true
  }

  try {
    return await send(token)
  } catch (error) {
    if (!isUnauthorized(error)) throw error
    if (!isGuest) {
      notifyUnauthorized()
      throw error
    }
    if (isNew) {
      clearGuestSession()
      throw error
    }
  }

  // Another request may have renewed the session, or the guest may have signed out meanwhile.
  const stored = getStoredGuestSession()
  if (!stored) throw new ApiError(401, 'unauthorized', 'Not signed in')
  const isRenewed = stored.token !== token && isGuestSessionValid(stored)
  const session = isRenewed ? stored : await issueGuestToken()
  try {
    return await send(session.token)
  } catch (error) {
    if (isUnauthorized(error)) clearGuestSession()
    throw error
  }
}

function isUnauthorized(error: unknown): boolean {
  return error instanceof ApiError && error.status === 401 && error.code === 'unauthorized'
}

/** Send a request and return the JSON of the response. Every failure is an ApiError. */
export async function apiFetch<T>(path: string, options: FetchOptions = {}): Promise<T> {
  if (options.auth === false) return request<T>(path, options, null)
  return withAuth((token) => request<T>(path, options, token))
}

async function request<T>(path: string, options: FetchOptions, token: string | null): Promise<T> {
  const { method = 'GET', body, query, signal, timeoutMs = DEFAULT_TIMEOUT_MS } = options
  const headers: Record<string, string> = { Accept: 'application/json' }
  if (body !== undefined) headers['Content-Type'] = 'application/json'
  if (token) headers.Authorization = `Bearer ${token}`

  const controller = new AbortController()
  const abort = () => controller.abort()
  if (signal?.aborted) abort()
  signal?.addEventListener('abort', abort)
  let timedOut = false
  const timer = setTimeout(() => {
    timedOut = true
    abort()
  }, timeoutMs)

  try {
    const response = await fetch(buildApiUrl(path, query), {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
      signal: controller.signal,
    })
    if (!response.ok) throw await readApiError(response)
    if (response.status === 204) return undefined as T
    return (await response.json()) as T
  } catch (error) {
    if (error instanceof ApiError) throw error
    if (timedOut) throw new ApiError(0, 'timeout', 'The API took too long to answer.')
    // Cancelled by the caller, which TanStack Query expects to see as it is
    if (signal?.aborted) throw error
    if (error instanceof SyntaxError) {
      throw new ApiError(0, 'invalid_response', 'The API sent an unexpected answer.')
    }
    throw networkError()
  } finally {
    clearTimeout(timer)
    signal?.removeEventListener('abort', abort)
  }
}
