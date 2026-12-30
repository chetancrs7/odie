import { expect, it } from 'vitest'

import { linkedGroups, linkText, readBet } from '@/utils/bets'
import type { CompleteLeg } from '@/utils/slip'

const BET = {
  status: 'ok',
  user_odds: 1.9,
  best_odds: 2,
  value_lost_pct: 5,
  ev_pct: 4.5,
  ev_best_pct: 10,
  kelly_fraction: 0.03,
  suggested_stake_pct: 0.02,
  suggested_stake_amount: 20,
  current_stake_pct: 0.05,
  over_exposure: true,
  bankroll_band: 'medium',
}
const MODEL = { selection_prob: 0.55, model_version: 'v1' }
const read = (
  bet: Record<string, unknown> | null,
  quant_baseline: Record<string, unknown> = MODEL,
) => readBet({ meta: { portfolio_assessment: bet, quant_baseline } })

it('reads a bet', () => {
  expect(read(BET)).toMatchObject({
    isCombined: false,
    price: 1.9,
    expected: 4.5,
    suggestedShare: 0.02,
    ownShare: 0.05,
    isOwnTooHigh: true,
    hasBankroll: true,
  })
})

it('shows no value or stake without an estimate of our own', () => {
  // The API then takes the chance from the price, which makes any better price look like value.
  expect(read(BET, { selection_prob: 0.55 })).toMatchObject({
    price: 1.9,
    valueLost: 5,
    expected: null,
    expectedAtBest: null,
    kellyShare: null,
    suggestedShare: null,
    suggestedAmount: null,
    ownShare: 0.05,
  })
})

it.each([null, {}, { status: 'skipped' }, { status: 'error' }, { status: 'not_implemented' }])(
  'has nothing to show for %o',
  (bet) => {
    expect(read(bet)).toBeNull()
  },
)

it('describes linked selections, and skips unknown ones', () => {
  const bet = read({
    status: 'multi_partial',
    mutually_exclusive: true,
    correlation_flags: [
      { pair: ['1x2_home', 'ou25_over'], relation: 'positive', message: '' },
      { pair: ['1x2_home', '1x2_draw'], relation: 'mutually_exclusive', message: '' },
      { pair: ['1x2_home', 'corners'], relation: 'positive', message: '' },
      'nonsense',
    ],
  })
  expect(bet).toMatchObject({ isCombined: true, isImpossible: true })
  expect(bet?.links.map(linkText)).toEqual([
    'Home win and over 2.5 goals often happen together.',
    'Home win and draw cannot both happen.',
  ])
})

it('groups the selections of the same match', () => {
  const leg = (id: string, matchId: string): CompleteLeg => ({
    id,
    matchId,
    text: '',
    selection: '1x2_home',
    price: 2,
  })
  const groups = linkedGroups([leg('a', 'm1'), leg('b', 'm2'), leg('c', 'm1')])
  expect(groups.map((group) => group.map(({ id }) => id))).toEqual([['a', 'c']])
})
