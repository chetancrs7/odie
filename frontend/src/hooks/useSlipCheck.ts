import { type QueryClient, useQueryClient } from '@tanstack/react-query'
import { useCallback, useEffect, useRef, useState } from 'react'

import { analyses, analyze, board, odds } from '@/api/endpoints'
import { ApiError } from '@/api/errors'
import type { AnalysisOut, Verdict } from '@/api/types'
import { errorMessage } from '@/lib/notify'
import { averagePrice, toSeries } from '@/utils/prices'
import { estimatedChance, headline } from '@/utils/report'
import type { CompleteLeg } from '@/utils/slip'

import { MAX_ANALYSES } from './useAnalyses'

export type CheckedLeg = {
  leg: CompleteLeg
  average: number | null
  /** Odie's estimate of the chance */
  chance: number | null
  verdict: Verdict | null
  reason: string
  isChecking: boolean
}

const PENDING = { average: null, chance: null, verdict: null, reason: '', isChecking: true }

/**
 * Compares the prices of a slip with the market, and gets a verdict for each. Verdicts that
 * exist already are used again. For the others, a quick analysis runs, one after the other.
 */
export function useSlipCheck() {
  const queryClient = useQueryClient()
  const [rows, setRows] = useState<CheckedLeg[]>([])
  const controllerRef = useRef<AbortController | null>(null)

  const check = useCallback(
    async (legs: CompleteLeg[]) => {
      controllerRef.current?.abort()
      const controller = new AbortController()
      controllerRef.current = controller
      const { signal } = controller
      const update = (id: string, values: Partial<CheckedLeg>) => {
        if (signal.aborted) return
        setRows((all) => all.map((row) => (row.leg.id === id ? { ...row, ...values } : row)))
      }
      setRows(legs.map((leg) => ({ leg, ...PENDING })))

      await Promise.all(
        legs.map(async (leg) => {
          const average = await loadAverage(queryClient, leg).catch(() => null)
          update(leg.id, { average })
        }),
      )
      let limit: string | null = null
      for (const leg of legs) {
        if (signal.aborted) return
        try {
          let report = await findReport(leg, signal)
          if (!report && limit === null) report = await runQuick(leg, signal)
          update(leg.id, {
            isChecking: false,
            verdict: report?.verdict ?? null,
            chance: estimatedChance(report?.report),
            reason: report ? headline(report.report, report.verdict).title : (limit ?? ''),
          })
        } catch (error) {
          if (signal.aborted) return
          const reason = errorMessage(error)
          // The next ones would be turned down as well.
          if (error instanceof ApiError && error.code === 'rate_limited') limit = reason
          update(leg.id, { isChecking: false, reason })
        }
      }
      void queryClient.invalidateQueries({ queryKey: ['analyses'] })
    },
    [queryClient],
  )

  useEffect(() => () => controllerRef.current?.abort(), [])
  return { rows, check, isChecking: rows.some((row) => row.isChecking) }
}

async function loadAverage(queryClient: QueryClient, leg: CompleteLeg): Promise<number | null> {
  const { ticks } = await queryClient.fetchQuery({
    queryKey: ['odds', leg.matchId],
    queryFn: ({ signal }) => odds.history(leg.matchId, {}, signal),
    staleTime: 60_000,
  })
  return averagePrice(toSeries(ticks.filter(({ market }) => market === leg.selection)))
}

/** The user's own latest analysis, a deep one if possible, or the one from the board */
async function findReport(leg: CompleteLeg, signal: AbortSignal): Promise<AnalysisOut | null> {
  const own = await analyses.list({ limit: MAX_ANALYSES }, signal)
  const fitting = own.items.filter(
    (item) => item.match_id === leg.matchId && item.selection === leg.selection,
  )
  const best = fitting.find((item) => item.depth_mode === 'deep') ?? fitting[0]
  if (best) return analyses.get(best.id, {}, signal)

  const { items } = await board.get({ window_hours: 168, limit: 100 }, signal)
  const shown = items.find(({ match }) => match.id === leg.matchId)?.latest_analysis
  if (shown?.selection !== leg.selection || !shown.share_token) return null
  return analyses.get(shown.analysis_id, { share_token: shown.share_token }, signal)
}

async function runQuick(leg: CompleteLeg, signal: AbortSignal): Promise<AnalysisOut> {
  const { analysis_id } = await analyze.run(
    { match_id: leg.matchId, selection: leg.selection, depth_mode: 'quick' },
    signal,
  )
  return analyses.get(analysis_id, {}, signal)
}
