import { Anchor, Button, Card, Container, Stack, Text, Title } from '@mantine/core'
import { Link, Navigate, Outlet, useLocation } from 'react-router'

import { loginPath } from '@/auth/next'
import { useAuth } from '@/auth/useAuth'
import { PageSkeleton } from '@/components/LoadingStates'

/** For pages that need a token, of a user or a guest. */
export function RequireAuth() {
  const { isLoading, isAuthenticated } = useAuth()
  const { pathname, search } = useLocation()
  if (isLoading) return <PageSkeleton />
  if (!isAuthenticated) return <Navigate to={loginPath(pathname + search)} replace />
  return <Outlet />
}

/** For pages that need an account. Guests see why, instead of being sent away. */
export function RequireUser() {
  const { isLoading, isOidcUser, isGuest } = useAuth()
  const { pathname, search } = useLocation()
  if (isLoading) return <PageSkeleton />
  if (isOidcUser) return <Outlet />
  if (isGuest) return <SignInRequiredCard next={pathname + search} />
  return <Navigate to={loginPath(pathname + search)} replace />
}

function SignInRequiredCard({ next }: { next: string }) {
  const { signIn, canSignIn } = useAuth()
  return (
    <Container size="xs" py={80}>
      <Card>
        <Stack align="center" ta="center">
          <Title order={2}>Sign in to access this page</Title>
          <Text c="dimmed">This page needs a full account. Sign in to continue.</Text>
          <Button onClick={() => void signIn(next)} disabled={!canSignIn}>
            Sign in
          </Button>
          <Anchor component={Link} to="/dashboard" size="sm">
            or continue as guest
          </Anchor>
        </Stack>
      </Card>
    </Container>
  )
}
