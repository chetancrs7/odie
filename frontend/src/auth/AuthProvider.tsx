import { notifications } from '@mantine/notifications'
import {
  type ReactNode,
  useCallback,
  useEffect,
  useLayoutEffect,
  useMemo,
  useSyncExternalStore,
} from 'react'
import {
  type AuthContextProps,
  AuthProvider as OidcAuthProvider,
  type AuthProviderProps,
  useAuth as useOidcAuth,
} from 'react-oidc-context'

import { env } from '@/config/env'
import { queryClient } from '@/config/queryClient'
import { logger } from '@/logger'

import {
  clearGuestSession,
  getStoredGuestSession,
  isGuestSessionValid,
  issueGuestToken,
  subscribeToGuestSession,
} from './guest'
import { rememberNextPath } from './next'
import { getAuthTokenSync, setOidcTokenProvider, setOnUnauthorized } from './token'
import { OdieAuthContext, type OdieAuthValue } from './useAuth'

const oidcConfig: AuthProviderProps = {
  authority: env.oidcIssuer,
  client_id: env.oidcClientId,
  redirect_uri: env.oidcRedirectUri,
  post_logout_redirect_uri: env.oidcPostLogoutRedirectUri,
  response_type: 'code',
  scope: env.oidcScope,
  automaticSilentRenew: true,
  extraQueryParams: env.oidcAudience ? { audience: env.oidcAudience } : undefined,
  // Removes the one-time code from the address. AuthCallbackPage then goes to the next page.
  onSigninCallback: () => {
    window.history.replaceState({}, document.title, window.location.pathname)
  },
}

/** Provides useAuth(), for signed-in users as well as guests. */
export function OdieAuthProvider({ children }: { children: ReactNode }) {
  if (!env.oidcConfigured) return <SessionProvider oidc={null}>{children}</SessionProvider>
  return (
    <OidcAuthProvider {...oidcConfig}>
      <OidcSessionProvider>{children}</OidcSessionProvider>
    </OidcAuthProvider>
  )
}

function OidcSessionProvider({ children }: { children: ReactNode }) {
  return <SessionProvider oidc={useOidcAuth()}>{children}</SessionProvider>
}

function SessionProvider({
  oidc,
  children,
}: {
  oidc: AuthContextProps | null
  children: ReactNode
}) {
  // An expired session still counts, because the API client renews it with the next request.
  const guest = useSyncExternalStore(subscribeToGuestSession, getStoredGuestSession)
  const isOidcUser = oidc?.isAuthenticated ?? false
  const oidcToken = isOidcUser ? (oidc?.user?.access_token ?? null) : null
  const oidcError = oidc?.error ?? null

  // A layout effect, so that it runs before the first requests of the pages.
  useLayoutEffect(() => {
    setOidcTokenProvider(() => oidcToken)
    return () => setOidcTokenProvider(null)
  }, [oidcToken])

  useEffect(() => {
    setOnUnauthorized(() => {
      void oidc?.removeUser()
      notifications.show({
        id: 'session-expired',
        color: 'red',
        title: 'Signed out',
        message: 'Your session is no longer valid. Please sign in again.',
      })
    })
    return () => setOnUnauthorized(null)
  }, [oidc])

  // The account replaces the guest, who would otherwise come back after signing out.
  useEffect(() => {
    if (isOidcUser) clearGuestSession()
  }, [isOidcUser])

  useEffect(() => {
    if (!oidcError) return
    logger.warn('sign-in problem', oidcError)
    if ('source' in oidcError && oidcError.source === 'signinRedirect') {
      notifications.show({
        color: 'red',
        title: 'Cannot sign in',
        message: 'The sign-in service cannot be reached. Please try again later.',
      })
    }
  }, [oidcError])

  const signIn = useCallback(
    async (next = '/dashboard', email?: string) => {
      if (!oidc) {
        notifications.show({
          color: 'yellow',
          title: 'Sign-in is not set up',
          message: 'OIDC is not configured in dev. Continue as a guest instead.',
        })
        return
      }
      rememberNextPath(next)
      await oidc.signinRedirect(email ? { login_hint: email } : undefined)
    },
    [oidc],
  )

  const signOut = useCallback(async () => {
    clearGuestSession()
    // The next user must not see data of this one.
    queryClient.clear()
    if (isOidcUser) await oidc?.signoutRedirect()
  }, [oidc, isOidcUser])

  const startGuest = useCallback(async () => {
    if (isOidcUser || isGuestSessionValid(getStoredGuestSession())) return
    await issueGuestToken()
  }, [isOidcUser])

  const value = useMemo<OdieAuthValue>(() => {
    const isGuest = !isOidcUser && guest !== null
    const profile = isOidcUser ? oidc?.user?.profile : undefined
    return {
      isLoading: oidc?.isLoading ?? false,
      isAuthenticated: isOidcUser || isGuest,
      isGuest,
      isOidcUser,
      subject: profile?.sub ?? (isGuest ? guest.subject : null),
      displayName: profile?.name ?? profile?.preferred_username ?? profile?.email ?? null,
      canSignIn: oidc !== null,
      error: oidcError,
      signIn,
      signOut,
      startGuest,
      getToken: () => getAuthTokenSync().token,
    }
  }, [oidc, oidcError, isOidcUser, guest, signIn, signOut, startGuest])

  return <OdieAuthContext value={value}>{children}</OdieAuthContext>
}
