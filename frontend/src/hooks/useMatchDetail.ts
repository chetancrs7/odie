import { skipToken, useQuery } from '@tanstack/react-query'

import { matches } from '@/api/endpoints'

export function useMatchDetail(matchId: string | null) {
  return useQuery({
    queryKey: ['match', matchId],
    queryFn: matchId ? ({ signal }) => matches.get(matchId, signal) : skipToken,
    staleTime: 60_000,
  })
}
