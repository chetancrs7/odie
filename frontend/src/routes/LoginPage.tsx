import { Alert, Button, Card, Container, Stack, Title, Tooltip } from '@mantine/core'
import { Info } from 'lucide-react'
import { useState } from 'react'
import { Navigate, useNavigate, useSearchParams } from 'react-router'

import { safeNextPath } from '@/auth/next'
import { useAuth } from '@/auth/useAuth'
import { showError } from '@/lib/notify'

export default function LoginPage() {
  const { isLoading, isOidcUser, canSignIn, signIn, startGuest } = useAuth()
  const [params] = useSearchParams()
  const navigate = useNavigate()
  const [isStarting, setIsStarting] = useState(false)
  const next = safeNextPath(params.get('next'))

  // Guests stay, because this is where they can sign in with an account.
  if (isOidcUser) return <Navigate to={next} replace />

  const continueAsGuest = async () => {
    setIsStarting(true)
    try {
      await startGuest()
      await navigate(next, { replace: true })
    } catch (error) {
      showError(error, 'Cannot start guest mode')
    } finally {
      setIsStarting(false)
    }
  }

  return (
    <Container size={460} py={{ base: 48, md: 88 }}>
      <Title order={1} ta="center" mb="xl">
        Sign in to Odie
      </Title>
      <Card>
        <Stack>
          <Button
            size="md"
            onClick={() => void continueAsGuest()}
            loading={isStarting}
            disabled={isLoading}
          >
            Continue as Guest (Demo)
          </Button>
          <Tooltip label="OIDC not configured in dev" disabled={canSignIn}>
            <Button
              size="md"
              variant="default"
              loading={isLoading}
              // data-disabled instead of disabled, which would also turn off the tooltip
              data-disabled={!canSignIn || undefined}
              aria-disabled={!canSignIn}
              onClick={canSignIn ? () => void signIn(next) : undefined}
            >
              Sign in with account
            </Button>
          </Tooltip>
          <Alert color="gray" icon={<Info size={18} />}>
            Guest mode is rate-limited (3 quick analyses / 1 deep analysis per hour) and cannot
            access Settings, Watchlist, or Calibration.
          </Alert>
        </Stack>
      </Card>
    </Container>
  )
}
