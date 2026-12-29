import { type Mock, vi } from 'vitest'

import { type GuestSession, storeGuestSession } from '@/auth/guest'

export function jsonResponse(body: unknown, status = 200, headers = {}): Response {
  return new Response(JSON.stringify(body), { status, headers })
}

export function errorResponse(status: number, code: string, headers = {}): Response {
  return jsonResponse(
    { error: { code, message: `${code} message`, details: null } },
    status,
    headers,
  )
}

export function guestTokenResponse(token = 'new-token'): Response {
  return jsonResponse({
    access_token: token,
    token_type: 'Bearer',
    expires_in: 7200,
    subject: 'guest:new',
  })
}

/** Replaces the network. Each call gets the next answer, and one too many fails. */
export function mockFetch(...answers: (Response | Error)[]): Mock<typeof fetch> {
  const mock = vi.fn<typeof fetch>()
  for (const answer of answers) {
    if (answer instanceof Error) mock.mockRejectedValueOnce(answer)
    else mock.mockResolvedValueOnce(answer)
  }
  mock.mockRejectedValue(new Error('unexpected request'))
  vi.stubGlobal('fetch', mock)
  return mock
}

export function signInAsGuest(session: Partial<GuestSession> = {}): void {
  storeGuestSession({
    token: 'old-token',
    subject: 'guest:old',
    expiresAt: Date.now() + 60_000,
    ...session,
  })
}

/** Path and token of every request */
export function requests(mock: Mock<typeof fetch>): [string, string | null][] {
  return mock.mock.calls.map(([url, init]) => [
    String(url),
    new Headers(init?.headers).get('Authorization'),
  ])
}
