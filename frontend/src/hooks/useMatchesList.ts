import { skipToken, useQuery } from '@tanstack/react-query'

import { matches } from '@/api/endpoints'
import { useAuth } from '@/auth/useAuth'

// The most that the API returns at once
const LIMIT = 100
// The board also shows matches that have just started.
const LOOK_BACK_MS = 60 * 60 * 1000

/** The next matches with a summary of their prices, the earliest first */
export function useUpcomingMatches() {
  const { isAuthenticated } = useAuth()
  return useQuery({
    queryKey: ['matches', 'upcoming'],
    queryFn: isAuthenticated
      ? ({ signal }) =>
          matches.list(
            { from: new Date(Date.now() - LOOK_BACK_MS).toISOString(), limit: LIMIT },
            signal,
          )
      : skipToken,
    staleTime: 60_000,
  })
}
