import { MantineProvider } from '@mantine/core'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'

import { OdieAuthProvider } from '@/auth/AuthProvider'
import { getStoredGuestSession } from '@/auth/guest'
import { env } from '@/config/env'
import { routes } from '@/routes'
import { guestTokenResponse, jsonResponse, signInAsGuest } from '@/test/helpers'

// Covers guests and visitors. Signed-in users need a provider.
beforeEach(() => {
  env.oidcConfigured = false
  vi.stubGlobal('scrollTo', () => undefined)
  vi.stubGlobal('fetch', async (url: string) =>
    url.endsWith('/guest-token') ? guestTokenResponse() : jsonResponse({ status: 'ok' }),
  )
})
afterEach(() => {
  env.oidcConfigured = true
})

function open(path: string) {
  const router = createMemoryRouter(routes, { initialEntries: [path] })
  render(
    <MantineProvider env="test">
      <OdieAuthProvider>
        <RouterProvider router={router} />
      </OdieAuthProvider>
    </MantineProvider>,
  )
  return router
}

const heading = (name: string | RegExp) => screen.findByRole('heading', { name })

it.each([
  ['/', /Understand why the line moves/],
  ['/how-it-works', 'How Odie works'],
  ['/login', 'Sign in to Odie'],
  ['/report/abc', 'Shared report'],
  ['/this-does-not-exist', /404/],
])('%s is open to everyone', async (path, name) => {
  open(path)
  expect(await heading(name)).toBeVisible()
})

it.each(['/dashboard', '/match/1', '/history', '/watchlist', '/calibration', '/settings'])(
  '%s sends visitors to the login page',
  async (path) => {
    const router = open(path)
    expect(await heading('Sign in to Odie')).toBeVisible()
    expect(router.state.location.search).toBe(`?next=${encodeURIComponent(path)}`)
  },
)

it.each([
  ['/dashboard', 'Dashboard'],
  ['/history', 'History'],
  ['/watchlist', 'Sign in to access this page'],
  ['/calibration', 'Sign in to access this page'],
  ['/settings', 'Sign in to access this page'],
])('%s shows guests "%s"', async (path, name) => {
  signInAsGuest()
  open(path)
  expect(await heading(name)).toBeVisible()
})

it('the demo button starts a guest session', async () => {
  open('/')
  await userEvent.click(await screen.findByRole('button', { name: 'Try Demo' }))
  expect(await heading('Dashboard')).toBeVisible()
  expect(getStoredGuestSession()?.token).toBe('new-token')
})

it('continuing as a guest leads to the page that was asked for', async () => {
  const router = open('/history')
  await userEvent.click(await screen.findByRole('button', { name: /Continue as Guest/ }))
  expect(await heading('History')).toBeVisible()
  expect(router.state.location.pathname).toBe('/history')
})

it('guests can sign out', async () => {
  signInAsGuest()
  open('/how-it-works')
  await userEvent.click(await screen.findByRole('button', { name: 'Account' }))
  await userEvent.click(await screen.findByRole('menuitem', { name: 'Sign out' }))
  expect(await heading('Sign in to Odie')).toBeVisible()
  expect(getStoredGuestSession()).toBeNull()
})
