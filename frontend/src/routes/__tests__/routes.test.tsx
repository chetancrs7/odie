import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'

import { getStoredGuestSession } from '@/auth/guest'
import { env } from '@/config/env'
import { openApp as open } from '@/test/app'
import { errorResponse, guestTokenResponse, jsonResponse, signInAsGuest } from '@/test/helpers'

// Covers guests and visitors. Signed-in users need a provider.
beforeEach(() => {
  env.oidcConfigured = false
  vi.stubGlobal('scrollTo', () => undefined)
  vi.stubGlobal('fetch', async (url: string) => {
    if (url.endsWith('/guest-token')) return guestTokenResponse()
    if (url.includes('/share/')) return errorResponse(404, 'not_found')
    return jsonResponse({ status: 'ok', items: [], total: 0 })
  })
})
afterEach(() => {
  env.oidcConfigured = true
})

const heading = (name: string | RegExp) => screen.findByRole('heading', { name })

it.each([
  ['/how-it-works', 'How Odie works'],
  ['/login', 'Sign in to Odie'],
  ['/report/abc', /This report does not exist/],
  ['/this-does-not-exist', 'Page not found'],
])('%s is open to everyone', async (path, name) => {
  open(path)
  expect(await heading(name)).toBeVisible()
})

it.each(['/dashboard', '/odds', '/deep?match=1', '/history', '/watchlist', '/risk-profile'])(
  '%s sends visitors to the login page',
  async (path) => {
    const router = open(path)
    expect(await heading('Sign in to Odie')).toBeVisible()
    expect(router.state.location.search).toBe(`?next=${encodeURIComponent(path)}`)
  },
)

it.each([
  ['/', 'Match board'],
  ['/odds', 'Odds history'],
  ['/quick', 'Quick analysis'],
  ['/deep', 'Deep analysis'],
  ['/history', 'History'],
  ['/shared', 'Shared report'],
  ['/bet-slip', 'Bet slip check'],
  ['/claim', 'Claim check'],
  ['/watchlist', 'Sign in to access this page'],
  ['/feedback', 'Sign in to access this page'],
  ['/risk-profile', 'Sign in to access this page'],
  ['/calibration', 'Sign in to access this page'],
])('%s shows guests "%s"', async (path, name) => {
  signInAsGuest()
  open(path)
  expect(await heading(name)).toBeVisible()
})

it('continuing as a guest leads to the page that was asked for', async () => {
  const router = open('/history')
  await userEvent.click(await screen.findByRole('button', { name: 'Continue as guest' }))
  expect(await heading('History')).toBeVisible()
  expect(router.state.location.pathname).toBe('/history')
  expect(getStoredGuestSession()?.token).toBe('new-token')
})

it('guests can sign out', async () => {
  signInAsGuest()
  open('/history')
  await userEvent.click(await screen.findByRole('button', { name: 'Account' }))
  await userEvent.click(await screen.findByRole('menuitem', { name: 'Sign out' }))
  expect(await heading('Sign in to Odie')).toBeVisible()
  expect(getStoredGuestSession()).toBeNull()
})
