import { createContext, useContext } from 'react'

export type OdieAuthValue = {
  /** True until it is known whether someone is signed in. */
  isLoading: boolean
  /** A signed-in user or a guest */
  isAuthenticated: boolean
  isGuest: boolean
  isOidcUser: boolean
  /** The ID of the user or guest */
  subject: string | null
  /** Name or email address of a signed-in user, if the provider sends one */
  displayName: string | null
  /** False if sign-in is not set up, as in development without Keycloak. */
  canSignIn: boolean
  /** Why signing in failed */
  error: Error | null
  /** Go to the sign-in provider, and afterwards to the given page. The email is filled in there. */
  signIn: (next?: string, email?: string) => Promise<void>
  signOut: () => Promise<void>
  startGuest: () => Promise<void>
  getToken: () => string | null
}

export const OdieAuthContext = createContext<OdieAuthValue | null>(null)

export function useAuth(): OdieAuthValue {
  const value = useContext(OdieAuthContext)
  if (!value) throw new Error('useAuth must be used inside OdieAuthProvider')
  return value
}
