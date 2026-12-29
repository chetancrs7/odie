import { skipToken, useQuery } from '@tanstack/react-query'
import { useMemo } from 'react'

import { odds } from '@/api/endpoints'
import type { OddsTickOut, Selection } from '@/api/types'
import { type PriceSeries, toSeries } from '@/utils/prices'
import { SELECTIONS } from '@/utils/selection'

export type MatchPrices = Record<Selection, PriceSeries[]>

function groupBySelection(ticks: OddsTickOut[]): MatchPrices {
  return Object.fromEntries(
    SELECTIONS.map((selection) => [
      selection,
      toSeries(ticks.filter(({ market }) => market === selection)),
    ]),
  ) as MatchPrices
}

/** Every price of a match, by selection and bookmaker. Waits until the match is known. */
export function useMatchOdds(matchId: string | null | undefined) {
  const query = useQuery({
    queryKey: ['odds', matchId],
    queryFn: matchId ? ({ signal }) => odds.history(matchId, {}, signal) : skipToken,
    staleTime: 60_000,
  })
  const ticks = query.data?.ticks
  const prices = useMemo(() => groupBySelection(ticks ?? []), [ticks])
  return { ...query, prices }
}
