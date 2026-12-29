const STORAGE_KEY = 'odie.login.next'
const DEFAULT_PATH = '/dashboard'

/**
 * Return where to go after signing in. Only accepts pages of this site, because anyone can
 * put another address into a link to the login page.
 */
export function safeNextPath(next: string | null): string {
  if (!next?.startsWith('/')) return DEFAULT_PATH
  let url: URL
  try {
    url = new URL(next, window.location.origin)
  } catch {
    return DEFAULT_PATH
  }
  const isLoop = url.pathname === '/login' || url.pathname === '/callback'
  if (url.origin !== window.location.origin || isLoop) return DEFAULT_PATH
  return url.pathname + url.search + url.hash
}

/** Return the address of the login page that leads back to this path. */
export function loginPath(next: string): string {
  return `/login?next=${encodeURIComponent(next)}`
}

// Kept in this tab while the browser is at the sign-in provider.
export function rememberNextPath(next: string): void {
  sessionStorage.setItem(STORAGE_KEY, safeNextPath(next))
}

export function readNextPath(): string {
  return safeNextPath(sessionStorage.getItem(STORAGE_KEY))
}

export function forgetNextPath(): void {
  sessionStorage.removeItem(STORAGE_KEY)
}
