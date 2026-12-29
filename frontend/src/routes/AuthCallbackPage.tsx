import { Button, Loader } from '@mantine/core'
import { useEffect, useState } from 'react'
import { Link, Navigate, useNavigate } from 'react-router'

import { forgetNextPath, readNextPath } from '@/auth/next'
import { useAuth } from '@/auth/useAuth'
import { EmptyState } from '@/components/ui'
import { PATHS } from '@/utils/links'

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
    if (!error) return <Navigate to={PATHS.login} replace />
    return (
      <main role="alert">
        <EmptyState
          isPageTitle
          title="Signing in did not work"
          text="It was cancelled or took too long. Please try again."
          action={
            <Button component={Link} to={PATHS.login} replace>
              Back to sign-in
            </Button>
          }
        />
      </main>
    )
  }

  return (
    <main role="status">
      <EmptyState
        isPageTitle
        icon={<Loader size={24} color="var(--odie-text-primary)" />}
        title="Signing you in"
      />
    </main>
  )
}
