import { describe, expect, it, vi } from 'vitest'

import { errorResponse, guestTokenResponse, mockFetch, signInAsGuest } from '@/test/helpers'

import {
  clearExpiredGuestSession,
  clearGuestSession,
  getStoredGuestSession,
  isGuestSessionValid,
  issueGuestToken,
  subscribeToGuestSession,
} from '../guest'

const KEY = 'odie.guest_token'

describe('issueGuestToken', () => {
  it('gets and stores a session', async () => {
    vi.spyOn(Date, 'now').mockReturnValue(1_000)
    const fetch = mockFetch(guestTokenResponse())
    const session = await issueGuestToken()
    expect(session).toEqual({
      token: 'new-token',
      subject: 'guest:new',
      expiresAt: 1_000 + 7_200_000,
    })
    expect(JSON.parse(localStorage.getItem(KEY) ?? '')).toEqual(session)
    expect(fetch.mock.calls[0]?.[0]).toBe('/api/v1/guest-token')
    expect(fetch.mock.calls[0]?.[1]?.method).toBe('POST')
  })

  it('shares one request between calls at the same time', async () => {
    const fetch = mockFetch(guestTokenResponse())
    const [first, second] = await Promise.all([issueGuestToken(), issueGuestToken()])
    expect(first).toBe(second)
    expect(fetch).toHaveBeenCalledTimes(1)
  })

  it('throws the error of the API, and can be tried again', async () => {
    mockFetch(errorResponse(429, 'rate_limited', { 'Retry-After': '9' }), guestTokenResponse())
    await expect(issueGuestToken()).rejects.toMatchObject({ code: 'rate_limited', retryAfter: 9 })
    expect(getStoredGuestSession()).toBeNull()
    await expect(issueGuestToken()).resolves.toMatchObject({ token: 'new-token' })
  })
})

describe('the stored session', () => {
  it('is null if there is none', () => {
    expect(getStoredGuestSession()).toBeNull()
  })

  it.each(['{broken', 'null', '{"token":"x"}'])('is null for %s', (raw) => {
    localStorage.setItem(KEY, raw)
    expect(getStoredGuestSession()).toBeNull()
  })

  it('is the same object until it changes', () => {
    signInAsGuest()
    expect(getStoredGuestSession()).toMatchObject({ subject: 'guest:old' })
    expect(getStoredGuestSession()).toBe(getStoredGuestSession())
  })

  it('is valid until it expires', () => {
    const session = { token: 't', subject: 's', expiresAt: Date.now() + 1000 }
    expect(isGuestSessionValid(session)).toBe(true)
    expect(isGuestSessionValid({ ...session, expiresAt: Date.now() - 1 })).toBe(false)
    expect(isGuestSessionValid(null)).toBe(false)
  })

  it('can be cleared, and tells its listeners', () => {
    signInAsGuest()
    const listener = vi.fn()
    const unsubscribe = subscribeToGuestSession(listener)
    clearGuestSession()
    expect(localStorage.getItem(KEY)).toBeNull()
    expect(listener).toHaveBeenCalledTimes(1)
    unsubscribe()
    signInAsGuest()
    expect(listener).toHaveBeenCalledTimes(1)
  })

  it('is removed at the start only if it has expired', () => {
    signInAsGuest()
    clearExpiredGuestSession()
    expect(getStoredGuestSession()).not.toBeNull()
    signInAsGuest({ expiresAt: Date.now() - 1 })
    clearExpiredGuestSession()
    expect(getStoredGuestSession()).toBeNull()
  })
})
