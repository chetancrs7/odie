import { afterEach, describe, expect, it, vi } from 'vitest'

import { getStoredGuestSession } from '@/auth/guest'
import { setOidcTokenProvider, setOnUnauthorized } from '@/auth/token'
import { env } from '@/config/env'
import {
  errorResponse,
  guestTokenResponse,
  jsonResponse,
  mockFetch,
  requests,
  signInAsGuest,
} from '@/test/helpers'

import { apiFetch, buildApiUrl } from '../client'

afterEach(() => {
  setOidcTokenProvider(null)
  setOnUnauthorized(null)
  env.apiBaseUrl = ''
  vi.useRealTimers()
})

describe('buildApiUrl', () => {
  it('is relative without a base URL', () => {
    expect(buildApiUrl('/api/v1/board')).toBe('/api/v1/board')
  })

  it('starts with the base URL', () => {
    env.apiBaseUrl = 'https://api.test'
    expect(buildApiUrl('/api/v1/board', { limit: 5 })).toBe('https://api.test/api/v1/board?limit=5')
  })

  it('leaves out missing values and encodes the others', () => {
    const query = { a: null, b: undefined, read: false, limit: 0, league: 'A & B/é' }
    expect(buildApiUrl('/x', query)).toBe('/x?read=false&limit=0&league=A+%26+B%2F%C3%A9')
  })
})

describe('apiFetch', () => {
  it('sends the token and returns the body', async () => {
    signInAsGuest()
    const fetch = mockFetch(jsonResponse({ items: [] }))
    await expect(apiFetch('/x')).resolves.toEqual({ items: [] })
    expect(requests(fetch)).toEqual([['/x', 'Bearer old-token']])
  })

  it('prefers the token of a signed-in user', async () => {
    signInAsGuest()
    setOidcTokenProvider(() => 'user-token')
    const fetch = mockFetch(jsonResponse({}))
    await apiFetch('/x')
    expect(requests(fetch)).toEqual([['/x', 'Bearer user-token']])
  })

  it('sends no token with auth: false', async () => {
    signInAsGuest()
    const fetch = mockFetch(jsonResponse({}))
    await apiFetch('/x', { auth: false })
    expect(requests(fetch)).toEqual([['/x', null]])
  })

  it('sends a body as JSON', async () => {
    const fetch = mockFetch(jsonResponse({}))
    await apiFetch('/x', { auth: false, method: 'POST', body: { a: 1 } })
    const init = fetch.mock.calls[0]?.[1]
    expect(init).toMatchObject({ method: 'POST', body: '{"a":1}' })
    expect(new Headers(init?.headers).get('Content-Type')).toBe('application/json')
  })

  it('returns undefined for 204', async () => {
    mockFetch(new Response(null, { status: 204 }))
    await expect(apiFetch('/x', { auth: false })).resolves.toBeUndefined()
  })

  it('throws the error of the API', async () => {
    mockFetch(errorResponse(429, 'rate_limited', { 'Retry-After': '30' }))
    await expect(apiFetch('/x', { auth: false })).rejects.toMatchObject({
      status: 429,
      code: 'rate_limited',
      retryAfter: 30,
    })
  })

  it('throws a general error if the body is not JSON', async () => {
    mockFetch(new Response('<h1>Bad gateway</h1>', { status: 502 }))
    await expect(apiFetch('/x', { auth: false })).rejects.toMatchObject({
      status: 502,
      code: 'http_error',
    })
  })

  it('throws network_error without an answer', async () => {
    mockFetch(new TypeError('Failed to fetch'))
    await expect(apiFetch('/x', { auth: false })).rejects.toMatchObject({
      status: 0,
      code: 'network_error',
    })
  })

  it('gives up after the timeout', async () => {
    vi.useFakeTimers()
    vi.stubGlobal('fetch', hangingFetch())
    const result = expect(apiFetch('/x', { auth: false, timeoutMs: 1000 })).rejects.toMatchObject({
      code: 'timeout',
    })
    await vi.advanceTimersByTimeAsync(1000)
    await result
  })

  it('passes on that the caller cancelled', async () => {
    vi.stubGlobal('fetch', hangingFetch())
    const controller = new AbortController()
    const result = apiFetch('/x', { auth: false, signal: controller.signal })
    controller.abort()
    await expect(result).rejects.toMatchObject({ name: 'AbortError' })
  })
})

describe('guest tokens', () => {
  it('renews a rejected token and repeats the request', async () => {
    signInAsGuest()
    const fetch = mockFetch(
      errorResponse(401, 'unauthorized'),
      guestTokenResponse(),
      jsonResponse({ ok: true }),
    )
    await expect(apiFetch('/x')).resolves.toEqual({ ok: true })
    expect(requests(fetch)).toEqual([
      ['/x', 'Bearer old-token'],
      ['/api/v1/guest-token', null],
      ['/x', 'Bearer new-token'],
    ])
    expect(getStoredGuestSession()?.token).toBe('new-token')
  })

  it('gives up if the new token is rejected as well', async () => {
    signInAsGuest()
    const fetch = mockFetch(
      errorResponse(401, 'unauthorized'),
      guestTokenResponse(),
      errorResponse(401, 'unauthorized'),
    )
    await expect(apiFetch('/x')).rejects.toMatchObject({ status: 401 })
    expect(fetch).toHaveBeenCalledTimes(3)
    expect(getStoredGuestSession()).toBeNull()
  })

  it('renews an expired token before the request', async () => {
    signInAsGuest({ expiresAt: Date.now() - 1 })
    const fetch = mockFetch(guestTokenResponse(), jsonResponse({}))
    await apiFetch('/x')
    expect(requests(fetch)).toEqual([
      ['/api/v1/guest-token', null],
      ['/x', 'Bearer new-token'],
    ])
  })

  it('asks for one new token when several requests are rejected', async () => {
    signInAsGuest()
    const fetch = vi.fn<typeof globalThis.fetch>(async (url, init) => {
      if (String(url).endsWith('/guest-token')) return guestTokenResponse()
      const isNew = new Headers(init?.headers).get('Authorization') === 'Bearer new-token'
      return isNew ? jsonResponse({}) : errorResponse(401, 'unauthorized')
    })
    vi.stubGlobal('fetch', fetch)
    await Promise.all([apiFetch('/a'), apiFetch('/b'), apiFetch('/c')])
    const tokenRequests = requests(fetch).filter(([url]) => url.endsWith('/guest-token'))
    expect(tokenRequests).toHaveLength(1)
  })

  it('does not start a session for someone who has none', async () => {
    const fetch = mockFetch()
    await expect(apiFetch('/x')).rejects.toMatchObject({ status: 401, code: 'unauthorized' })
    expect(fetch).not.toHaveBeenCalled()
  })

  it('does not renew the token of a signed-in user', async () => {
    signInAsGuest()
    setOidcTokenProvider(() => 'user-token')
    const onUnauthorized = vi.fn()
    setOnUnauthorized(onUnauthorized)
    const fetch = mockFetch(errorResponse(401, 'unauthorized'))
    await expect(apiFetch('/x')).rejects.toMatchObject({ status: 401 })
    expect(fetch).toHaveBeenCalledTimes(1)
    expect(onUnauthorized).toHaveBeenCalledTimes(1)
  })
})

/** Answers only when it is cancelled, like fetch. */
function hangingFetch(): typeof fetch {
  return (_url, init) =>
    new Promise((_resolve, reject) => {
      init?.signal?.addEventListener('abort', () =>
        reject(new DOMException('Aborted', 'AbortError')),
      )
    })
}
