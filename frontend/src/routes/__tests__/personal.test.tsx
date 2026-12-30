import { act, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, expect, it, vi } from 'vitest'

import { type AnalyzeStreamHandlers, streamAnalyze } from '@/api/sse'
import type { AnalysisOut, NotificationOut, WatchlistItemOut } from '@/api/types'
import { openApp } from '@/test/app'
import { errorResponse, jsonResponse, signInAsGuest } from '@/test/helpers'

vi.mock('@/api/sse', () => ({ streamAnalyze: vi.fn() }))

const MATCH = {
  id: 'm1',
  external_id: 'x1',
  league: 'EPL',
  home_team: 'Arsenal',
  away_team: 'Chelsea',
  kickoff_iso: '2030-01-05T15:00:00Z',
  status: 'scheduled',
  created_at_iso: '2030-01-01T00:00:00Z',
  updated_at_iso: '2030-01-01T00:00:00Z',
  odds_summary: {},
  markets_prices: {},
}
const ANALYSIS: AnalysisOut = {
  id: 'a1',
  match_id: 'm1',
  match_label: 'Arsenal vs Chelsea',
  league: 'EPL',
  selection: '1x2_home',
  depth_mode: 'deep',
  verdict: 'VALUE',
  confidence: 0.7,
  ev_pct: 4.5,
  share_token: 's1',
  created_at_iso: '2030-01-01T00:00:00Z',
  report: {
    verdict: 'VALUE',
    summary: 'The price is good.',
    narrative: 'Because.',
    meta: {
      quant_baseline: { selection_prob: 0.55, model_version: 'v1' },
      portfolio_assessment: {
        status: 'ok',
        user_odds: 1.9,
        best_odds: 2,
        value_lost_pct: 5,
        ev_pct: 4.5,
        ev_best_pct: 10,
        kelly_fraction: 0.03,
        suggested_stake_pct: 0.02,
        current_stake_pct: 0.05,
        over_exposure: true,
        bankroll_band: 'medium',
      },
      claim_analysis: {
        status: 'already_priced_in',
        claim_text: 'The striker is out',
        reasoning: 'The line moved.',
        published_at_iso: '2030-01-01T10:00:00Z',
        line_moved_at_iso: '2030-01-01T10:45:00Z',
        gap_minutes: 45,
        move_pct: -4.2,
        matched_news: [],
      },
    },
  },
  latency_ms: 1,
  errors: [],
  is_placeholder: false,
}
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
  current_best_odds: null,
  opening_price: null,
  movement_pct: null,
  latest_verdict: null,
  latest_confidence: null,
  latest_ev_pct: null,
  latest_analysis_id: null,
  latest_share_token: null,
  latest_analysis_at_iso: null,
  created_at_iso: '2030-01-01T00:00:00Z',
}
const ALERT: NotificationOut = {
  id: 3,
  read: false,
  created_at_iso: '2030-01-01T00:00:00Z',
  type: 'verdict_change',
  payload: {
    watchlist_id: 7,
    match_id: 'm1',
    match_label: 'Arsenal vs Chelsea',
    league: 'EPL',
    market: 'btts_yes',
    analysis_id: null,
    share_token: null,
    prev_verdict: 'WAIT',
    new_verdict: 'VALUE',
    confidence: null,
    ev_pct: null,
  },
}
const PROFILE = {
  user_id: 'user-1',
  risk_appetite: 'balanced',
  bankroll_band: null,
  max_exposure_pct: 0.02,
  books: [],
  leagues: [],
  depth_default: 'deep',
  created_at_iso: null,
  updated_at_iso: null,
}

let answers: Record<string, () => Response>
let sent: [string, unknown][]
let handlers: AnalyzeStreamHandlers

beforeEach(() => {
  sent = []
  answers = {
    '/board': () =>
      jsonResponse({ items: [{ match: MATCH, has_analysis: false, latest_analysis: null }] }),
    '/matches': () => jsonResponse({ items: [MATCH], total: 1 }),
    '/matches/m1': () => jsonResponse(MATCH),
    '/matches/m1/odds': () => jsonResponse({ ticks: [], bookmakers: [] }),
    '/analyses': () => jsonResponse({ items: [ANALYSIS], total: 1 }),
    '/analyses/a1': () => jsonResponse(ANALYSIS),
    '/analyses/share/s1': () => jsonResponse(ANALYSIS),
    '/analyses/a1/feedback': () => jsonResponse({ feedback: null }),
    '/watchlist': () => jsonResponse({ items: [], total: 0, unread_notifications: 0 }),
    '/notifications': () => jsonResponse({ items: [ALERT], total: 1, unread_count: 1 }),
    '/me/profile': () => jsonResponse(PROFILE),
  }
  vi.stubGlobal('scrollTo', () => undefined)
  vi.stubGlobal('fetch', async (address: string, init?: RequestInit) => {
    const path = new URL(address, 'http://localhost').pathname.replace('/api/v1', '')
    const method = init?.method ?? 'GET'
    if (method !== 'GET') {
      const body = typeof init?.body === 'string' ? (JSON.parse(init.body) as unknown) : null
      sent.push([`${method} ${path}`, body])
    }
    return (
      answers[`${method} ${path}`]?.() ??
      answers[path]?.() ??
      (method === 'GET' ? errorResponse(404, 'not_found') : jsonResponse({}))
    )
  })
  vi.mocked(streamAnalyze)
    .mockReset()
    .mockImplementation((_body, given) => {
      handlers = given
      return new AbortController()
    })
})

const button = (name: string | RegExp) => screen.findByRole('button', { name })

async function checkSlip(text: string) {
  await userEvent.type(await screen.findByLabelText('Slip text'), text)
  await waitFor(async () => expect(await button('Check slip')).toBeEnabled())
  await userEvent.click(await button('Check slip'))
}

it('checks the odds and stake of a slip with a deep analysis', async () => {
  signInAsGuest()
  openApp('/bet-slip')
  await checkSlip('Arsenal v Chelsea{Enter}Home win @ 1.90')
  await userEvent.type(await screen.findByLabelText('Stake on Arsenal v Chelsea'), '50')
  await userEvent.click(await button('Check this bet'))
  expect(streamAnalyze).toHaveBeenCalledWith(
    {
      match_id: 'm1',
      selection: '1x2_home',
      depth_mode: 'deep',
      bet_context: { user_odds: 1.9, stake: 50, bet_type: 'single', legs: null },
    },
    expect.anything(),
  )
  act(() =>
    handlers.onFinal?.({
      analysis_id: 'a1',
      share_token: 's1',
      verdict: 'VALUE',
      confidence: 0.7,
      ev_pct: 4.5,
      report: {},
      trace: [],
      errors: [],
    }),
  )
  expect(await screen.findByText('+4.5%')).toBeVisible()
  expect(screen.getByText(/Your stake is higher than the largest one/)).toBeVisible()
  expect(await button('Check again')).toBeEnabled()
})

it('checks linked selections in one combined bet', async () => {
  signInAsGuest()
  openApp('/bet-slip')
  await checkSlip('Arsenal v Chelsea{Enter}Home win @ 1.90{Enter}Over 2.5 @ 1.80')
  // The second selection has no verdict yet, so a quick analysis is tried and fails here.
  await userEvent.click(await screen.findByRole('radio', { name: 'One combined bet' }))
  await userEvent.click(await button('Check this bet'))
  expect(vi.mocked(streamAnalyze).mock.lastCall?.[0]).toMatchObject({
    depth_mode: 'deep',
    bet_context: { bet_type: 'multi', legs: [{ match_id: 'm1', selection: 'ou25_over' }] },
  })
})

it('other pages open the slip with a match', async () => {
  signInAsGuest()
  openApp('/bet-slip?match=m1&selection=1x2_away')
  expect(await screen.findByLabelText('Price')).toBeVisible()
  expect(screen.getByRole('textbox', { name: 'Selection' })).toHaveValue('Away win')
})

it('shows the bet and the claim in the report of their owner', async () => {
  openApp('/deep?match=m1&selection=1x2_home&analysis=a1', { asUser: true })
  expect(await screen.findByRole('heading', { name: 'Your bet' })).toBeVisible()
  expect(screen.getByText('Your stake, of your bankroll')).toBeVisible()
  expect(screen.getByText('Already in the price')).toBeVisible()
  expect(screen.getByText(/price moved by 4\.2% .*, 45 min after the news\./)).toBeVisible()
})

it('a shared report keeps the stake private', async () => {
  signInAsGuest()
  openApp('/report/s1')
  expect(await screen.findByRole('heading', { name: 'The bet that was checked' })).toBeVisible()
  expect(screen.getByText('Expected value at your price')).toBeVisible()
  expect(screen.queryByText(/stake/i)).not.toBeInTheDocument()
  expect(screen.queryByText('Was this helpful?')).not.toBeInTheDocument()
})

it('saves short feedback below a report', async () => {
  openApp('/deep?match=m1&selection=1x2_home&analysis=a1', { asUser: true })
  const useful = await screen.findByRole('group', { name: 'Was the analysis useful?' })
  expect(await button('Send feedback')).toBeDisabled()
  await userEvent.click(within(useful).getByRole('button', { name: 'Yes' }))
  await userEvent.click(await button('Send feedback'))
  await waitFor(() =>
    expect(sent).toEqual([
      ['POST /analyses/a1/feedback', { useful: true, verdict_right: null, note: null }],
    ]),
  )
})

it('guests are asked to sign in for feedback, stars and alerts', async () => {
  signInAsGuest()
  openApp('/deep?match=m1&selection=1x2_home&analysis=a1')
  expect(await screen.findByText(/to leave feedback on this analysis/)).toBeVisible()
  expect(screen.queryByRole('button', { name: /^Alerts/ })).not.toBeInTheDocument()
})

it('the star is off for guests', async () => {
  signInAsGuest()
  openApp('/dashboard')
  expect(await button('Follow Arsenal v Chelsea')).toBeDisabled()
})

it('the star follows a match with its own threshold', async () => {
  openApp('/dashboard', { asUser: true })
  await waitFor(async () => expect(await button('Follow Arsenal v Chelsea')).toBeEnabled())
  await userEvent.click(await button('Follow Arsenal v Chelsea'))
  const field = await screen.findByLabelText('Tell me when the price moves by')
  await userEvent.clear(field)
  await userEvent.type(field, '60')
  expect(await button('Follow')).toBeDisabled()
  await userEvent.clear(field)
  await userEvent.type(field, '7.5')
  // The match is followed already, for example since a click in another tab.
  answers['POST /watchlist'] = () =>
    jsonResponse({ error: { code: 'conflict', message: 'x', details: { watchlist_id: 7 } } }, 409)
  await userEvent.click(await button('Follow'))
  const values = { threshold_pct: 0.075, alert_on_verdict: true }
  await waitFor(() =>
    expect(sent).toEqual([
      ['POST /watchlist', { match_id: 'm1', market: '1x2_home', ...values }],
      ['PATCH /watchlist/7', values],
    ]),
  )
})

it('the watchlist changes the threshold of one match', async () => {
  answers['/watchlist'] = () =>
    jsonResponse({ items: [WATCHED], total: 1, unread_notifications: 0 })
  openApp('/watchlist', { asUser: true })
  await userEvent.click(await button('Change the alerts for Arsenal v Chelsea'))
  await userEvent.click(await screen.findByLabelText('Tell me when the verdict changes'))
  await userEvent.click(await button('Save'))
  await waitFor(() =>
    expect(sent).toEqual([
      ['PATCH /watchlist/7', { threshold_pct: 0.05, alert_on_verdict: false }],
    ]),
  )
})

it('the bell opens an alert and marks it as read', async () => {
  const router = openApp('/history', { asUser: true })
  await userEvent.click(await button('Alerts, 1 unread'))
  const alert = await screen.findByRole('menuitem', { name: /Arsenal v Chelsea/ })
  expect(alert).toHaveTextContent('the verdict changed from Wait to Value')
  await userEvent.click(alert)
  expect(router.state.location.pathname).toBe('/dashboard')
  expect(router.state.location.search).toBe('?match=m1&selection=btts_yes')
  await waitFor(() => expect(sent).toEqual([['POST /notifications/3/read', null]]))
})

it('saves the bankroll for stakes', async () => {
  openApp('/risk-profile', { asUser: true })
  await userEvent.click(await screen.findByRole('radio', { name: 'Medium', checked: false }))
  await userEvent.click(await button('Save changes'))
  await waitFor(() =>
    expect(sent[0]?.[1]).toMatchObject({ bankroll_band: 'medium', max_exposure_pct: 0.02 }),
  )
})
