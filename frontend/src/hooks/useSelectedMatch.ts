import { useSearchParams } from 'react-router'

import type { Selection } from '@/api/types'
import { isSelection } from '@/utils/selection'

import { useMatchDetail } from './useMatchDetail'
import { useUpcomingMatches } from './useMatchesList'

/**
 * The match and selection that a page is about. They are part of its address, so that links and
 * the back button work. Without a match in the address, it is the next one to kick off.
 */
export function useSelectedMatch() {
  const [params, setParams] = useSearchParams()
  const upcoming = useUpcomingMatches()
  const wanted = params.get('match')
  const listed = upcoming.data?.items.find(({ id }) => id === wanted)
  // Matches of the past are not in the list.
  const isElsewhere = wanted !== null && !upcoming.isPending && !listed
  const detail = useMatchDetail(isElsewhere ? wanted : null)
  const match = wanted ? (listed ?? detail.data) : upcoming.data?.items[0]

  const asked = params.get('selection')
  const selection: Selection = isSelection(asked) ? asked : '1x2_home'

  const show = (matchId: string, next: Selection) =>
    setParams({ match: matchId, selection: next }, { replace: true })

  return {
    match,
    selection,
    hasSelection: isSelection(asked),
    params,
    isPending: isElsewhere ? detail.isPending : upcoming.isPending,
    error: isElsewhere ? detail.error : upcoming.error,
    refetch: () => void (isElsewhere ? detail.refetch() : upcoming.refetch()),
    setMatch: (matchId: string) => show(matchId, selection),
    setSelection: (next: Selection) => match && show(match.id, next),
    showAnalysis: (analysisId: string) =>
      match && setParams({ match: match.id, selection, analysis: analysisId }, { replace: true }),
  }
}
