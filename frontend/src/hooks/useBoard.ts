import { skipToken, useQuery } from '@tanstack/react-query'

import { board } from '@/api/endpoints'
import { useAuth } from '@/auth/useAuth'

const REFRESH_MS = 60_000
// The most that the API returns
const WEEK_HOURS = 168
const LIMIT = 100

/** The matches of the next seven days, each with Odie's latest analysis */
export function useBoard() {
  const { isAuthenticated } = useAuth()
  return useQuery({
    queryKey: ['board'],
    queryFn: isAuthenticated
      ? ({ signal }) => board.get({ window_hours: WEEK_HOURS, limit: LIMIT }, signal)
      : skipToken,
    staleTime: REFRESH_MS,
    refetchInterval: REFRESH_MS,
  })
}
