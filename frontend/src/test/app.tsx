import { MantineProvider } from '@mantine/core'
import { Notifications, notifications } from '@mantine/notifications'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render } from '@testing-library/react'
import type { ReactElement } from 'react'
import { createMemoryRouter, RouterProvider } from 'react-router'

import { OdieAuthProvider } from '@/auth/AuthProvider'
import { setOidcTokenProvider } from '@/auth/token'
import { OdieAuthContext, type OdieAuthValue } from '@/auth/useAuth'
import { routes } from '@/routes'

const USER: OdieAuthValue = {
  isLoading: false,
  isAuthenticated: true,
  isGuest: false,
  isOidcUser: true,
  subject: 'user-1',
  displayName: 'Maya Okafor',
  canSignIn: true,
  error: null,
  signIn: () => Promise.resolve(),
  signOut: () => Promise.resolve(),
  startGuest: () => Promise.resolve(),
  getToken: () => 'token',
}

type Options = { asUser?: boolean }

/** Open a page of the app, without a cache from earlier tests. */
export function openApp(path: string, { asUser = false }: Options = {}) {
  notifications.clean()
  setOidcTokenProvider(asUser ? () => 'token' : null)
  const router = createMemoryRouter(routes, { initialEntries: [path] })
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(
    <MantineProvider env="test">
      <Notifications />
      <QueryClientProvider client={queryClient}>
        {asUser ? (
          <OdieAuthContext value={USER}>
            <RouterProvider router={router} />
          </OdieAuthContext>
        ) : (
          <OdieAuthProvider>
            <RouterProvider router={router} />
          </OdieAuthProvider>
        )}
      </QueryClientProvider>
    </MantineProvider>,
  )
  return router
}

/** For components that need no router and no data */
export function renderUi(ui: ReactElement) {
  return render(<MantineProvider env="test">{ui}</MantineProvider>)
}
