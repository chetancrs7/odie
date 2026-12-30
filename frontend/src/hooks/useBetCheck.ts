import { useQueryClient } from '@tanstack/react-query'
import { useEffect, useEffectEvent, useState } from 'react'

import type { AnalysisOut } from '@/api/types'
import { showError } from '@/lib/notify'
import type { CompleteLeg } from '@/utils/slip'

import { type DeepRunRequest, useDeepRun } from './useDeepRun'
import { reportQuery } from './useReport'

/** At most this many besides the first one */
const MAX_OTHER_LEGS = 5

function isAbout(request: DeepRunRequest | null, leg: CompleteLeg, isCombined: boolean): boolean {
  return (
    request?.match_id === leg.matchId &&
    request.selection === leg.selection &&
    request.bet_context?.user_odds === leg.price &&
    (request.bet_context.bet_type === 'multi') === isCombined
  )
}

/**
 * Checks bets with a deep analysis each, one at a time. It goes on while the user looks at other
 * pages, like every deep analysis.
 */
export function useBetCheck() {
  const run = useDeepRun()
  const queryClient = useQueryClient()
  const [results, setResults] = useState<{ request: DeepRunRequest; analysis: AnalysisOut }[]>([])

  const { final, request } = run
  const onFinal = useEffectEvent((analysisId: string) => {
    if (!request?.bet_context) return
    queryClient
      .fetchQuery(reportQuery(analysisId))
      .then((analysis) => setResults((all) => [{ request, analysis }, ...all]))
      .catch((error: unknown) => showError(error, 'The result could not be loaded'))
      .finally(run.clear)
  })
  useEffect(() => {
    if (final) onFinal(final.analysis_id)
  }, [final])

  const isOwnRun = Boolean(request?.bet_context)
  return {
    /** Any deep analysis, as only one can run at a time */
    isBusy: run.isStreaming || (isOwnRun && final !== null),
    trace: run.trace,
    error: isOwnRun ? run.error : null,
    isLimited: isOwnRun && run.errorCode === 'rate_limited',
    stop: run.stop,
    isChecking: (leg: CompleteLeg, isCombined = false) =>
      (run.isStreaming || final !== null) && isAbout(request, leg, isCombined),
    resultOf: (leg: CompleteLeg, isCombined = false) =>
      results.find((one) => isAbout(one.request, leg, isCombined))?.analysis,
    /** `others` are further selections of the same bet. */
    check: (leg: CompleteLeg, label: string, stake: number | null, others: CompleteLeg[] = []) =>
      run.start(
        {
          match_id: leg.matchId,
          selection: leg.selection,
          depth_mode: 'deep',
          bet_context: {
            user_odds: leg.price,
            stake,
            bet_type: others.length > 0 ? 'multi' : 'single',
            legs:
              others.length > 0
                ? others
                    .slice(0, MAX_OTHER_LEGS)
                    .map(({ matchId, selection }) => ({ match_id: matchId, selection }))
                : null,
          },
        },
        label,
      ),
  }
}
