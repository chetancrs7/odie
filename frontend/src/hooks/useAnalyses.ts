import { useQuery } from '@tanstack/react-query'

import { analyses } from '@/api/endpoints'

import { useAuth } from '@/auth/useAuth'

/** The most that the API returns at once */
export const MAX_ANALYSES = 100

/** The caller's own analyses, newest first */
export function useAnalyses(params: { limit?: number; offset?: number } = {}) {
  const { subject } = useAuth()
  return useQuery({
    // With the user, so that nobody sees the list of the one before.
    queryKey: ['analyses', subject, params],
    queryFn: ({ signal }) => analyses.list(params, signal),
  })
}
