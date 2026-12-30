import type { ReportJson, Selection } from '@/api/types'

import type { CompleteLeg } from './slip'
import { estimatedChance } from './report'
import { isSelection, SELECTION_INFO } from './selection'

export type Link = { first: Selection; second: Selection; relation: string }

/** What the API found out about the user's own bet. Percentages, except for the shares. */
export type BetResult = {
  /** Several selections in one bet, of which only the links are checked */
  isCombined: boolean
  price: number | null
  bestPrice: number | null
  /** Negative if the user's price is better than the best one now */
  valueLost: number | null
  expected: number | null
  expectedAtBest: number | null
  /** Shares of the bankroll: 0.02 is 2% */
  kellyShare: number | null
  suggestedShare: number | null
  suggestedAmount: number | null
  ownShare: number | null
  isOwnTooHigh: boolean
  hasBankroll: boolean
  links: Link[]
  isImpossible: boolean
}

const number = (value: unknown): number | null =>
  typeof value === 'number' && Number.isFinite(value) ? value : null

function readLinks(flags: unknown): Link[] {
  if (!Array.isArray(flags)) return []
  return (flags as unknown[]).flatMap((flag) => {
    if (typeof flag !== 'object' || flag === null) return []
    const { pair, relation } = flag as Record<string, unknown>
    if (!Array.isArray(pair) || typeof relation !== 'string') return []
    const [first, second] = (pair as unknown[]).map(String)
    if (first === undefined || second === undefined) return []
    return isSelection(first) && isSelection(second) ? [{ first, second, relation }] : []
  })
}

/** Null if the analysis was not about a bet, or the bet could not be checked */
export function readBet(report: ReportJson): BetResult | null {
  const bet = report.meta?.portfolio_assessment
  if (!bet || (bet.status !== 'ok' && bet.status !== 'multi_partial')) return null
  // Without an estimate, the API takes the chance from the price itself. Set against another
  // price, that looks like value where there is none, so nothing that depends on it is shown.
  const hasEstimate = estimatedChance(report) !== null
  const ifEstimated = (value: unknown) => (hasEstimate ? number(value) : null)
  return {
    isCombined: bet.status === 'multi_partial',
    price: number(bet.user_odds),
    bestPrice: number(bet.best_odds),
    valueLost: number(bet.value_lost_pct),
    expected: ifEstimated(bet.ev_pct),
    expectedAtBest: ifEstimated(bet.ev_best_pct),
    kellyShare: ifEstimated(bet.kelly_fraction),
    suggestedShare: ifEstimated(bet.suggested_stake_pct),
    suggestedAmount: ifEstimated(bet.suggested_stake_amount),
    ownShare: number(bet.current_stake_pct),
    isOwnTooHigh: bet.over_exposure === true,
    hasBankroll: typeof bet.bankroll_band === 'string',
    links: readLinks(bet.correlation_flags),
    isImpossible: bet.mutually_exclusive === true,
  }
}

const RELATIONS: Record<string, string> = {
  mutually_exclusive: 'cannot both happen',
  positive: 'often happen together',
  negative: 'rarely happen together',
}

/** "Home win and over 2.5 goals often happen together." */
export function linkText({ first, second, relation }: Link): string {
  const names = `${SELECTION_INFO[first].label} and ${SELECTION_INFO[second].label.toLowerCase()}`
  return `${names} ${RELATIONS[relation] ?? 'are linked'}.`
}

/** Selections of the same match, for each match with more than one of them */
export function linkedGroups(legs: CompleteLeg[]): CompleteLeg[][] {
  const ids = [...new Set(legs.map(({ matchId }) => matchId))]
  return ids
    .map((id) => legs.filter(({ matchId }) => matchId === id))
    .filter((group) => group.length > 1)
}
