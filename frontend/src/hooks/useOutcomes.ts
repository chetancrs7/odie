import { useQueries } from '@tanstack/react-query'

import { analyses, matches, odds } from '@/api/endpoints'
import type { AnalysisSummary } from '@/api/types'
import { averagePrice, toSeries } from '@/utils/prices'
import { estimatedChance } from '@/utils/report'

import { useNow } from './useNow'

export type Outcome = {
  kickoff: string | null
  /** The average price when the analysis was made */
  priceThen: number | null
  /** Odie's estimate as a price */
  estimate: number | null
  /** The last average price before kick-off, or null if the match has not started */
  priceAtKickoff: number | null
}

const STALE_MS = 60_000

/**
 * What the price did after each analysis. The API has no list of this, so it takes up to three
 * requests per analysis. Use it for one page of a list, not for all of it.
 */
export function useOutcomes(items: AnalysisSummary[]): Outcome[] {
  const now = useNow()
  const matchIds = [...new Set(items.map((item) => item.match_id))]
  // Quick analyses, and other markets than the match result, have no estimate.
  const estimated = items.filter(
    ({ depth_mode, selection }) => depth_mode === 'deep' && selection.startsWith('1x2'),
  )
  const matchQueries = useQueries({
    queries: matchIds.map((id) => ({
      queryKey: ['match', id],
      queryFn: ({ signal }: { signal: AbortSignal }) => matches.get(id, signal),
      staleTime: STALE_MS,
    })),
  })
  const oddsQueries = useQueries({
    queries: matchIds.map((id) => ({
      queryKey: ['odds', id],
      queryFn: ({ signal }: { signal: AbortSignal }) => odds.history(id, {}, signal),
      staleTime: STALE_MS,
    })),
  })
  const reportQueries = useQueries({
    queries: estimated.map(({ id }) => ({
      queryKey: ['report', id, null],
      queryFn: ({ signal }: { signal: AbortSignal }) => analyses.get(id, {}, signal),
      staleTime: STALE_MS,
    })),
  })

  return items.map((item) => {
    const index = matchIds.indexOf(item.match_id)
    const kickoff = matchQueries[index]?.data?.kickoff_iso ?? null
    const ticks = oddsQueries[index]?.data?.ticks ?? []
    const series = toSeries(ticks.filter(({ market }) => market === item.selection))
    const report = reportQueries.find(({ data }) => data?.id === item.id)?.data?.report
    const chance = estimatedChance(report)
    const kickoffAt = kickoff ? Date.parse(kickoff) : Infinity
    return {
      kickoff,
      priceThen: averagePrice(series, Date.parse(item.created_at_iso)),
      estimate: chance && 1 / chance,
      priceAtKickoff: kickoffAt <= now ? averagePrice(series, kickoffAt) : null,
    }
  })
}

/** Whether the price ended closer to Odie's estimate. Null if that cannot be told. */
export function movedTowardUs({ priceThen, estimate, priceAtKickoff }: Outcome): boolean | null {
  if (priceThen === null || estimate === null || priceAtKickoff === null) return null
  if (Math.abs(priceAtKickoff - priceThen) < 0.005) return null
  return Math.sign(priceAtKickoff - priceThen) === Math.sign(estimate - priceThen)
}
