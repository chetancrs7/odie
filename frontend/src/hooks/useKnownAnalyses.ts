import type { DepthMode, Selection, Verdict } from '@/api/types'
import { estimatedChance } from '@/utils/report'

import { MAX_ANALYSES, useAnalyses } from './useAnalyses'
import { useBoard } from './useBoard'
import { useReport } from './useReport'

export type KnownAnalysis = {
  id: string
  /** Set for analyses of Odie itself, which need it to be opened */
  shareToken: string | null
  selection: Selection
  verdict: Verdict
  depth: DepthMode | null
  createdAt: string
}

/** The latest analyses of a match: the user's own, or else the one from the board */
export function useKnownAnalyses(matchId: string | undefined) {
  const own = useAnalyses({ limit: MAX_ANALYSES })
  const board = useBoard()
  const onBoard = board.data?.items.find(({ match }) => match.id === matchId)?.latest_analysis
  const known: KnownAnalysis[] = (own.data?.items ?? [])
    .filter((item) => item.match_id === matchId)
    .map((item) => ({
      id: item.id,
      shareToken: null,
      selection: item.selection,
      verdict: item.verdict,
      depth: item.depth_mode,
      createdAt: item.created_at_iso,
    }))
  if (onBoard) {
    known.push({
      id: onBoard.analysis_id,
      shareToken: onBoard.share_token,
      selection: onBoard.selection,
      verdict: onBoard.verdict,
      depth: null,
      createdAt: onBoard.created_at_iso,
    })
  }
  return {
    isPending: own.isPending || board.isPending,
    find: (selection: Selection, depth?: DepthMode) =>
      known.find((item) => item.selection === selection && (!depth || item.depth === depth)),
  }
}

/** The latest analysis of a selection with its report, and what Odie estimates */
export function useKnownReport(matchId: string | undefined, selection: Selection) {
  const { find, isPending } = useKnownAnalyses(matchId)
  const latest = find(selection)
  const deep = find(selection, 'deep')
  const latestReport = useReport(latest?.id ?? null, latest?.shareToken)
  // Only deep analyses have an estimate.
  const deepReport = useReport(deep?.id ?? null, deep?.shareToken)
  return {
    latest,
    report: latestReport.data,
    deep: deepReport.data ?? (latestReport.data?.depth_mode === 'deep' ? latestReport.data : null),
    chance: estimatedChance(deepReport.data?.report) ?? estimatedChance(latestReport.data?.report),
    isPending: isPending || (latest !== undefined && latestReport.isPending),
  }
}
