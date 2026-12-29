import { Button, Container, Loader, Stack, Text, Title } from '@mantine/core'
import { useEffect, useState } from 'react'
import { Link, Navigate, useNavigate } from 'react-router'

import { forgetNextPath, readNextPath } from '@/auth/next'
import { useAuth } from '@/auth/useAuth'

/** Where the sign-in provider sends the browser. The AuthProvider does the actual work. */
export default function AuthCallbackPage() {
  const { isLoading, isOidcUser, error } = useAuth()
  const navigate = useNavigate()
  const [next] = useState(readNextPath)

  useEffect(() => {
    if (!isOidcUser) return
    forgetNextPath()
    void navigate(next, { replace: true })
  }, [isOidcUser, navigate, next])

  if (!isLoading && !isOidcUser) {
    // Opened without coming from the provider
    if (!error) return <Navigate to="/login" replace />
    return (
      <Container size="xs" py={80} ta="center" role="alert">
        <Title order={2}>Signing in did not work</Title>
        <Text c="dimmed" mt="sm">
          It was cancelled or took too long. Please try again.
        </Text>
        <Button component={Link} to="/login" replace mt="lg">
          Back to sign-in
        </Button>
      </Container>
    )
  }

  return (
    <Stack align="center" py={120} role="status">
      <Loader aria-hidden="true" />
      <Text c="dimmed">Signing you in…</Text>
    </Stack>
  )
}
