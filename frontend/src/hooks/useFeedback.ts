import { skipToken, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { feedback } from '@/api/endpoints'
import type { FeedbackIn } from '@/api/types'
import { showError } from '@/lib/notify'

/** What the user has said about an analysis. The API keeps one entry per analysis. */
export function useFeedback(analysisId: string | null) {
  return useQuery({
    queryKey: ['feedback', analysisId],
    queryFn: analysisId ? ({ signal }) => feedback.get(analysisId, signal) : skipToken,
  })
}

export function useSendFeedback(onSent: () => void) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ analysisId, body }: { analysisId: string; body: FeedbackIn }) =>
      feedback.post(analysisId, body),
    onSuccess: onSent,
    onError: (error) => showError(error, 'Your feedback was not sent'),
    onSettled: (_data, _error, { analysisId }) =>
      Promise.all(
        // The last two count the answers.
        [['feedback', analysisId], ['calibration'], ['reliability']].map((queryKey) =>
          queryClient.invalidateQueries({ queryKey }),
        ),
      ),
  })
}
