import { createContext, useContext } from 'react'

import type { AnalyzeRequest } from '@/api/types'

import type { AnalyzeStreamState } from './useAnalyzeStream'

export type DeepRunRequest = Extract<AnalyzeRequest, { bet_context?: unknown }> & {
  depth_mode: 'deep'
}

export type DeepRun = AnalyzeStreamState & {
  request: DeepRunRequest | null
  start: (request: DeepRunRequest, matchLabel: string) => void
  stop: () => void
  /** Forget the analysis that has ended */
  clear: () => void
  alertWhenReady: boolean
  setAlertWhenReady: (value: boolean) => void
}

export const DeepRunContext = createContext<DeepRun | null>(null)

/** The deep analysis that runs in this tab. It goes on while the user opens other pages. */
export function useDeepRun(): DeepRun {
  const value = useContext(DeepRunContext)
  if (!value) throw new Error('useDeepRun must be used inside DeepRunProvider')
  return value
}
