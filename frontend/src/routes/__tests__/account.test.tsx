import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, expect, it, vi } from 'vitest'

import type { CalibrationResponse } from '@/api/types'
import { openApp } from '@/test/app'
import { errorResponse, jsonResponse, signInAsGuest } from '@/test/helpers'

const PROFILE = {
  user_id: 'user-1',
  risk_appetite: 'balanced',
  bankroll_band: null,
  max_exposure_pct: 0.02,
  books: [] as string[],
  leagues: ['EPL'],
  depth_default: 'deep',
  created_at_iso: '2030-01-01T00:00:00Z' as string | null,
  updated_at_iso: null,
}
const CALIBRATION: CalibrationResponse = {
  user_id: 'user-1',
  estimates: {
    total: 6,
    settled: 4,
    pending: 2,
    unmapped: 0,
    brier_score: 0.0654,
    buckets: [
      { bucket: '0.1-0.2', count: 0, mean_estimate: null, actual_win_rate: null, gap: null },
      { bucket: '0.6-0.7', count: 4, mean_estimate: 0.65, actual_win_rate: 0.5, gap: -0.15 },
    ],
  },
  feedback: {
    total: 5,
    useful_true: 3,
    useful_false: 1,
    verdict_right_true: 0,
    verdict_right_false: 0,
  },
}

let answers: Record<string, () => Response>
let sent: [string, unknown][]

beforeEach(() => {
  sent = []
  answers = {
    '/me/profile': () => jsonResponse(PROFILE),
    '/me/calibration': () => jsonResponse(CALIBRATION),
    '/me/reliability?group_by=market': () =>
      jsonResponse({
        group_by: 'market',
        groups: [
          {
            key: '1x2_home',
            total: 4,
            verdict_right_true: 3,
            verdict_right_false: 1,
            accuracy: 0.75,
          },
        ],
      }),
    '/me/reliability?group_by=league': () => jsonResponse({ group_by: 'league', groups: [] }),
    '/board': () => jsonResponse({ items: [] }),
    '/matches': () => jsonResponse({ items: [], total: 0 }),
    '/analyses': () => jsonResponse({ items: [], total: 0 }),
    '/notifications': () => jsonResponse({ items: [], total: 0, unread_count: 0 }),
  }
  vi.stubGlobal('scrollTo', () => undefined)
  vi.stubGlobal('fetch', async (address: string, init?: RequestInit) => {
    const url = new URL(address, 'http://localhost')
    const path = url.pathname.replace('/api/v1', '')
    const method = init?.method ?? 'GET'
    if (method !== 'GET') {
      sent.push([
        `${method} ${path}`,
        typeof init?.body === 'string' ? (JSON.parse(init.body) as unknown) : null,
      ])
      return method === 'DELETE' ? new Response(null, { status: 204 }) : jsonResponse(PROFILE)
    }
    return (answers[path + url.search] ?? answers[path])?.() ?? errorResponse(404, 'not_found')
  })
})

const button = (name: string) => screen.findByRole('button', { name })

it('saves bookmakers, leagues and the largest stake', async () => {
  openApp('/risk-profile', { asUser: true })
  await userEvent.type(
    await screen.findByRole('textbox', { name: 'Bookmakers' }),
    'Pinnacle{Enter}',
  )
  await userEvent.type(
    screen.getByRole('textbox', { name: 'Bookmakers' }),
    `${'x'.repeat(65)}{Enter}`,
  )
  await userEvent.type(screen.getByRole('textbox', { name: 'Leagues' }), 'La Liga{Enter}')
  await userEvent.click(screen.getByRole('radio', { name: 'Quick' }))
  const largest = screen.getByLabelText('Largest stake')
  await userEvent.clear(largest)
  await userEvent.type(largest, '5')
  await userEvent.click(await button('Save changes'))
  await waitFor(() =>
    expect(sent).toEqual([
      [
        'PUT /me/profile',
        {
          risk_appetite: 'balanced',
          bankroll_band: null,
          max_exposure_pct: 0.05,
          books: ['Pinnacle'],
          leagues: ['EPL', 'La Liga'],
          depth_default: 'quick',
        },
      ],
    ]),
  )
})

it('taking a change back leaves nothing to save', async () => {
  openApp('/risk-profile', { asUser: true })
  const books = await screen.findByRole('textbox', { name: 'Bookmakers' })
  await userEvent.type(books, 'Pinnacle{Enter}')
  expect(await button('Save changes')).toBeEnabled()
  await userEvent.type(books, '{Backspace}')
  expect(await button('Save changes')).toBeDisabled()
})

it('resets a saved profile', async () => {
  openApp('/risk-profile', { asUser: true })
  const reset = await button('Reset to defaults')
  answers['/me/profile'] = () => jsonResponse({ ...PROFILE, leagues: [], created_at_iso: null })
  await userEvent.click(reset)
  expect(await screen.findByText('The defaults apply again.')).toBeVisible()
  expect(sent).toEqual([['DELETE /me/profile', null]])
  await waitFor(() => expect(reset).not.toBeInTheDocument())
})

it('shows the calibration in numbers', async () => {
  openApp('/calibration', { asUser: true })
  expect(await screen.findByText('0.065')).toBeVisible()
  const table = within(screen.getByRole('region', { name: 'Your estimates by size' }))
  expect(table.getAllByRole('row')).toHaveLength(2)
  expect(table.getByRole('row', { name: '60–70% 4 65% 50% 15 too high' })).toBeVisible()
  expect(screen.getByText('3 of 4, 75%')).toBeVisible()
  expect(screen.getByText('No answers yet')).toBeVisible()
})

it('groups the rated verdicts by market or league', async () => {
  openApp('/calibration', { asUser: true })
  expect(await screen.findByText('3 right, 1 wrong')).toBeVisible()
  await userEvent.click(screen.getByRole('radio', { name: 'By league' }))
  expect(await screen.findByText('You have not rated a verdict yet.')).toBeVisible()
})

it('explains an empty calibration', async () => {
  const estimates = {
    ...CALIBRATION.estimates,
    total: 0,
    pending: 0,
    brier_score: null,
    buckets: [],
  }
  answers['/me/calibration'] = () =>
    jsonResponse({ ...CALIBRATION, estimates, feedback: { ...CALIBRATION.feedback, total: 0 } })
  openApp('/calibration', { asUser: true })
  expect(await screen.findByText('Your estimates will appear here')).toBeVisible()
  expect(screen.getByText(/^Rate a few analyses/)).toBeVisible()
  expect(screen.queryByText('The numbers')).not.toBeInTheDocument()
})

it('the first Tab reaches a link that skips the menu', async () => {
  signInAsGuest()
  openApp('/dashboard')
  await screen.findByRole('heading', { level: 1 })
  await userEvent.tab()
  const link = screen.getByRole('link', { name: 'Skip to content' })
  expect(link).toHaveFocus()
  await userEvent.keyboard('{Enter}')
  expect(screen.getByRole('main')).toHaveFocus()
})

it('every page has its own title', async () => {
  signInAsGuest()
  openApp('/history')
  await waitFor(() => expect(document.title).toBe('History · Odie'))
})

it('a shared report is named after its match and verdict', async () => {
  signInAsGuest()
  answers['/analyses/share/s1'] = () =>
    jsonResponse({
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
      report: { verdict: 'VALUE', summary: 'The price is good. '.repeat(20) },
      latency_ms: 1,
      errors: [],
      is_placeholder: false,
    })
  openApp('/report/s1')
  await waitFor(() => expect(document.title).toBe('Arsenal v Chelsea: Value · Odie'))
  const description = document.head.querySelector('meta[name="description"]')
  expect(description?.getAttribute('content')).toHaveLength(160)
})
