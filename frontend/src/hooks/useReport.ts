import { queryOptions, skipToken, useQuery } from '@tanstack/react-query'

import { analyses } from '@/api/endpoints'

/** The API only opens analyses of someone else with their share token. */
export function reportQuery(analysisId: string, shareToken: string | null = null) {
  return queryOptions({
    queryKey: ['report', analysisId, shareToken],
    queryFn: ({ signal }) =>
      analyses.get(analysisId, shareToken ? { share_token: shareToken } : {}, signal),
    staleTime: 60_000,
  })
}

export function useReport(analysisId: string | null, shareToken: string | null = null) {
  const options = reportQuery(analysisId ?? '', shareToken)
  return useQuery({ ...options, queryFn: analysisId ? options.queryFn : skipToken })
}

/** Works without signing in. */
export function useShareReport(shareToken: string) {
  return useQuery({
    queryKey: ['share-report', shareToken],
    queryFn: ({ signal }) => analyses.getShare(shareToken, signal),
    staleTime: 300_000,
  })
}
