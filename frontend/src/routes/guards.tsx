import { Button, Group } from '@mantine/core'
import { IconLock } from '@tabler/icons-react'
import { Link, Navigate, Outlet, useLocation } from 'react-router'

import { loginPath } from '@/auth/next'
import { useAuth } from '@/auth/useAuth'
import { Glyph } from '@/components/icons'
import { Card, EmptyState, Page } from '@/components/ui'
import { PATHS } from '@/utils/links'

const TITLES: Record<string, string> = {
  [PATHS.watchlist]: 'Watchlist and alerts',
  [PATHS.feedback]: 'Feedback',
  [PATHS.risk]: 'Risk profile',
  [PATHS.calibration]: 'Calibration',
}

/** For pages that need a token, of a user or a guest. */
export function RequireAuth() {
  const { isLoading, isAuthenticated } = useAuth()
  const { pathname, search } = useLocation()
  if (isLoading) return <div role="status" aria-label="Loading" />
  if (!isAuthenticated) return <Navigate to={loginPath(pathname + search)} replace />
  return <Outlet />
}

/** For pages that need an account. Guests see why, instead of being sent away. */
export function RequireUser() {
  const { isOidcUser } = useAuth()
  const { pathname, search } = useLocation()
  if (isOidcUser) return <Outlet />
  return (
    <Page title={TITLES[pathname] ?? 'Account needed'}>
      <Card>
        <EmptyState
          icon={<Glyph icon={IconLock} size={24} />}
          title="Sign in to access this page"
          text="Odie keeps this with your account, so it is not available to guests."
          action={
            <Group gap={8} justify="center">
              <Button component={Link} to={loginPath(pathname + search)}>
                Sign in
              </Button>
              <Button component={Link} to={PATHS.board} variant="default">
                Back to the match board
              </Button>
            </Group>
          }
        />
      </Card>
    </Page>
  )
}
