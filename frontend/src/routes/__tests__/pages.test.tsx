import { act, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, expect, it, vi } from 'vitest'

import { type AnalyzeStreamHandlers, streamAnalyze } from '@/api/sse'
import type {
  AnalysisOut,
  BoardItem,
  MatchDetailOut,
  UserProfileOut,
  WatchlistItemOut,
} from '@/api/types'
import { openApp } from '@/test/app'
import { errorResponse, guestTokenResponse, jsonResponse, signInAsGuest } from '@/test/helpers'

vi.mock('@/api/sse', () => ({ streamAnalyze: vi.fn() }))

const MATCH: MatchDetailOut = {
  id: 'm1',
  external_id: 'x1',
  league: 'EPL',
  home_team: 'Arsenal',
  away_team: 'Chelsea',
  kickoff_iso: '2030-01-05T15:00:00Z',
  status: 'scheduled',
  created_at_iso: '2030-01-01T00:00:00Z',
  updated_at_iso: '2030-01-01T00:00:00Z',
  odds_summary: {
    '1x2_home': {
      best_price: '1.900',
      best_bookmaker: 'Kestrel',
      opening_price: '2.100',
      movement_pct: -9.5,
      n_ticks: 2,
    },
  },
  markets_prices: {},
}
const ANALYSIS: AnalysisOut = {
  id: 'a1',
  match_id: 'm1',
  match_label: 'Arsenal vs Chelsea',
  league: 'EPL',
  selection: '1x2_home',
  depth_mode: 'deep',
  verdict: 'TRAP_PASS',
  confidence: 0.78,
  ev_pct: -2.1,
  share_token: 's1',
  created_at_iso: '2030-01-01T00:00:00Z',
  report: {
    verdict: 'TRAP_PASS',
    confidence: 0.78,
    ev_pct: -2.1,
    summary: 'The price fell too far. Nothing explains it.',
    narrative: '**Sharp** money',
  },
  latency_ms: 1,
  errors: [],
  is_placeholder: false,
}
const BOARD_ITEM: BoardItem = {
  match: MATCH,
  has_analysis: true,
  latest_analysis: {
    analysis_id: 'a1',
    selection: '1x2_home',
    verdict: 'TRAP_PASS',
    confidence: 0.78,
    ev_pct: -2.1,
    share_token: 's1',
    created_at_iso: '2030-01-01T00:00:00Z',
    is_placeholder: false,
  },
}

const tick = (bookmaker: string, hour: number, price: string) => ({
  market: '1x2_home',
  bookmaker,
  price,
  timestamp_iso: `2030-01-04T${hour}:00:00Z`,
  is_opening: false,
  is_closing: false,
})
const TICKS = [
  tick('Kestrel', 10, '2.10'),
  tick('Kestrel', 14, '1.90'),
  tick('Harrow', 10, '2.10'),
  tick('Harrow', 15, '1.90'),
]
const WATCHED: WatchlistItemOut = {
  id: 7,
  match_id: 'm1',
  match_label: 'Arsenal vs Chelsea',
  league: 'EPL',
  kickoff_iso: MATCH.kickoff_iso,
  market: '1x2_home',
  threshold_pct: 0.05,
  alert_on_verdict: true,
  last_notified_at_iso: null,
  current_best_odds: '1.900',
  opening_price: '2.100',
  movement_pct: -9.5,
  latest_verdict: 'WAIT',
  latest_confidence: null,
  latest_ev_pct: null,
  latest_analysis_id: null,
  latest_share_token: null,
  latest_analysis_at_iso: null,
  created_at_iso: '2030-01-01T00:00:00Z',
}
const PROFILE: UserProfileOut = {
  user_id: 'user-1',
  risk_appetite: 'balanced',
  bankroll_band: null,
  max_exposure_pct: 0.02,
  books: ['Kestrel'],
  leagues: ['EPL'],
  depth_default: 'deep',
  created_at_iso: null,
  updated_at_iso: null,
}

let answers: Record<string, () => Response>
let asked: string[]
let sent: { method: string; path: string; body: unknown }[]
let handlers: AnalyzeStreamHandlers
let controller: AbortController

beforeEach(() => {
  asked = []
  sent = []
  answers = {
    '/healthz': () => jsonResponse({ status: 'ok' }),
    '/guest-token': () => guestTokenResponse(),
    '/board': () => jsonResponse({ items: [BOARD_ITEM] }),
    '/matches': () => jsonResponse({ items: [MATCH], total: 1 }),
    '/matches/m1': () => jsonResponse(MATCH),
    '/matches/m1/odds': () => jsonResponse({ ticks: TICKS, bookmakers: ['Kestrel', 'Harrow'] }),
    '/analyses': () => jsonResponse({ items: [ANALYSIS], total: 1 }),
    '/analyses/a1': () => jsonResponse(ANALYSIS),
    '/analyses/share/s1': () => jsonResponse(ANALYSIS),
    '/analyses/a1/feedback': () => jsonResponse({ feedback: null }),
    '/watchlist': () => jsonResponse({ items: [WATCHED], total: 1, unread_notifications: 0 }),
    '/watchlist/7': () => jsonResponse(WATCHED),
    '/notifications': () => jsonResponse({ items: [], total: 0, unread_count: 0 }),
    '/me/profile': () => jsonResponse(PROFILE),
  }
  vi.stubGlobal('scrollTo', () => undefined)
  vi.stubGlobal('fetch', async (address: string, init?: RequestInit) => {
    const url = new URL(address, 'http://localhost')
    const path = url.pathname.replace('/api/v1', '')
    asked.push(path + url.search)
    const method = init?.method ?? 'GET'
    if (method !== 'GET' && typeof init?.body === 'string') {
      sent.push({ method, path, body: JSON.parse(init.body) as unknown })
    }
    return answers[path]?.() ?? errorResponse(404, 'not_found')
  })
  vi.mocked(streamAnalyze)
    .mockReset()
    .mockImplementation((_body, given) => {
      handlers = given
      controller = new AbortController()
      return controller
    })
})

const link = (name: string | RegExp) => screen.findByRole('link', { name })
const button = (name: string | RegExp) => screen.findByRole('button', { name })
const heading = (name: string | RegExp) => screen.findByRole('heading', { name })
const finish = (id: string) => {
  answers[`/analyses/${id}`] = () => jsonResponse({ ...ANALYSIS, id })
  act(() =>
    handlers.onFinal?.({
      analysis_id: id,
      share_token: 's2',
      verdict: 'TRAP_PASS',
      confidence: 0.5,
      ev_pct: 0,
      report: ANALYSIS.report,
      trace: [],
      errors: [],
    }),
  )
}

it('the board shows the matches, filters them, and explains the first one', async () => {
  signInAsGuest()
  openApp('/dashboard')
  expect(await heading(/Arsenal v Chelsea/)).toBeVisible()
  expect(await heading('The price fell too far')).toBeVisible()
  expect(asked).toContain('/analyses/a1')
  await userEvent.click(await button(/^Value/))
  expect(await screen.findByText('No match is rated Value right now')).toBeVisible()
})

it('analyses of Odie itself are opened with their share token', async () => {
  signInAsGuest()
  answers['/analyses'] = () => jsonResponse({ items: [], total: 0 })
  openApp('/dashboard')
  expect(await heading('The price fell too far')).toBeVisible()
  expect(asked).toContain('/analyses/a1?share_token=s1')
})

it('an error is not shown as an empty board', async () => {
  signInAsGuest()
  answers['/board'] = () => errorResponse(500, 'internal')
  openApp('/dashboard')
  expect(await screen.findByText('The matches could not be loaded')).toBeVisible()
  expect(screen.queryByText('No upcoming matches')).not.toBeInTheDocument()
})

it('odds history lists the changes of the chosen market', async () => {
  signInAsGuest()
  openApp('/odds?match=m1&selection=1x2_home')
  expect(await heading('Home win fell from 2.10 to 1.90')).toBeVisible()
  expect(screen.getByText('Followed Kestrel')).toBeVisible()
})

it('runs a quick analysis', async () => {
  signInAsGuest()
  answers['/analyses'] = () => jsonResponse({ items: [], total: 0 })
  answers['/board'] = () => jsonResponse({ items: [{ ...BOARD_ITEM, latest_analysis: null }] })
  openApp('/quick?match=m1&selection=1x2_home')
  await userEvent.click(await button('Run quick analysis'))
  expect(streamAnalyze).toHaveBeenCalledWith(
    { match_id: 'm1', selection: '1x2_home', depth_mode: 'quick' },
    expect.anything(),
  )
  answers['/analyses'] = () =>
    jsonResponse({ items: [{ ...ANALYSIS, id: 'a2', depth_mode: 'quick' }], total: 1 })
  finish('a2')
  expect(await heading('The price fell too far')).toBeVisible()
})

it('a deep analysis goes on while the user looks at other pages', async () => {
  signInAsGuest()
  openApp('/deep?match=m1&selection=1x2_draw')
  await userEvent.click(await button('Run deep analysis'))
  expect(streamAnalyze).toHaveBeenCalledWith(
    expect.objectContaining({ match_id: 'm1', selection: '1x2_draw', depth_mode: 'deep' }),
    expect.anything(),
  )
  await userEvent.click(await link('History'))
  expect(await heading('History')).toBeVisible()
  expect(controller.signal.aborted).toBe(false)

  finish('a2')
  expect(await screen.findByText('The deep analysis is ready')).toBeVisible()
  await userEvent.click(within(screen.getByRole('alert')).getByRole('link'))
  expect(await screen.findByText('Sharp')).toBeVisible()
})

it('a deep analysis can be stopped, and repeated after an error', async () => {
  signInAsGuest()
  openApp('/deep?match=m1&selection=1x2_draw')
  await userEvent.click(await button('Run deep analysis'))
  act(() => handlers.onNodeStarted?.({ node: 'data_hunter', label: '' }))
  act(() => handlers.onError?.({ message: 'boom', retryable: true }))
  expect(await screen.findByText(/boom/)).toBeVisible()
  await userEvent.click(await button('Try again'))
  expect(streamAnalyze).toHaveBeenCalledTimes(2)
  await userEvent.click(await button('Stop analysis'))
  expect(controller.signal.aborted).toBe(true)
})

it('signing out stops a running analysis', async () => {
  signInAsGuest()
  openApp('/deep?match=m1&selection=1x2_draw')
  await userEvent.click(await button('Run deep analysis'))
  await userEvent.click(await button('Account'))
  await userEvent.click(await screen.findByRole('menuitem', { name: 'Sign out' }))
  await waitFor(() => expect(controller.signal.aborted).toBe(true))
})

it('a missing analysis is explained', async () => {
  signInAsGuest()
  openApp('/deep?match=m1&selection=1x2_home&analysis=gone')
  expect(await screen.findByText('This analysis does not exist')).toBeVisible()
})

it('history leads to the saved report', async () => {
  signInAsGuest()
  openApp('/history')
  const href = (await link('Arsenal v Chelsea')).getAttribute('href') ?? ''
  const [path, search] = href.split('?')
  expect(path).toBe('/deep')
  expect(Object.fromEntries(new URLSearchParams(search))).toEqual({
    match: 'm1',
    selection: '1x2_home',
    analysis: 'a1',
  })
})

it('visitors can read a shared report with its odds, but not run it again', async () => {
  openApp('/report/s1')
  expect(await heading('The price fell too far')).toBeVisible()
  expect(screen.getByText('Sharp')).toBeVisible()
  expect(screen.queryByRole('button', { name: 'Analyze again' })).not.toBeInTheDocument()
  await waitFor(() => expect(asked.some((url) => url.startsWith('/matches/m1/odds'))).toBe(true))
})

it('a shared report stays readable without a guest session', async () => {
  answers['/guest-token'] = () => errorResponse(429, 'rate_limited')
  vi.spyOn(console, 'warn').mockImplementation(() => undefined)
  openApp('/report/s1')
  expect(await screen.findByText('Sharp')).toBeVisible()
})

it('the watchlist changes alerts for one match or for all', async () => {
  openApp('/watchlist', { asUser: true })
  await userEvent.click(await screen.findByRole('switch', { name: /Arsenal v Chelsea/ }))
  await waitFor(() =>
    expect(sent).toEqual([
      { method: 'PATCH', path: '/watchlist/7', body: { alert_on_verdict: false } },
    ]),
  )
  await waitFor(() => expect(screen.getByRole('radio', { name: '10%' })).toBeEnabled())
  await userEvent.click(screen.getByRole('radio', { name: '10%' }))
  await waitFor(() => expect(sent.at(-1)?.body).toEqual({ threshold_pct: 0.1 }))
})

it('feedback is sent with the fields that the API has', async () => {
  openApp('/feedback?analysis=a1', { asUser: true })
  await userEvent.click(await screen.findByRole('radio', { name: /missing source/ }))
  await userEvent.type(screen.getByLabelText('Which source is wrong or missing?'), 'Too old')
  await userEvent.type(screen.getByLabelText(/Link to a source/), 'https://news.example/1')
  await userEvent.click(await button('Send feedback'))
  await waitFor(() =>
    expect(sent).toEqual([
      {
        method: 'POST',
        path: '/analyses/a1/feedback',
        body: { useful: false, note: 'Source: Too old\nhttps://news.example/1' },
      },
    ]),
  )
})

it('saving the risk profile keeps the other settings', async () => {
  openApp('/risk-profile', { asUser: true })
  expect(await button('Save changes')).toBeDisabled()
  await userEvent.click(screen.getByRole('radio', { name: /Cautious/ }))
  await userEvent.click(await button('Save changes'))
  await waitFor(() =>
    expect(sent).toEqual([
      {
        method: 'PUT',
        path: '/me/profile',
        body: {
          risk_appetite: 'conservative',
          bankroll_band: null,
          max_exposure_pct: 0.02,
          books: ['Kestrel'],
          leagues: ['EPL'],
          depth_default: 'deep',
        },
      },
    ]),
  )
})

it('a bet slip uses the verdicts that exist', async () => {
  signInAsGuest()
  openApp('/bet-slip')
  await userEvent.type(
    await screen.findByLabelText('Slip text'),
    'Arsenal v Chelsea{Enter}Home win @ 1.85',
  )
  await userEvent.click(await button('Check slip'))
  expect(await screen.findByText('Trap / Pass')).toBeVisible()
  expect(streamAnalyze).not.toHaveBeenCalled()
})
