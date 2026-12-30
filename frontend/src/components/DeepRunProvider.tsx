import { notifications } from '@mantine/notifications'
import { useQueryClient } from '@tanstack/react-query'
import { type ReactNode, useEffect, useEffectEvent, useMemo, useState } from 'react'
import { useLocation, useNavigate } from 'react-router'

import { useAnalyzeStream } from '@/hooks/useAnalyzeStream'
import { type DeepRun, DeepRunContext, type DeepRunRequest } from '@/hooks/useDeepRun'
import { PATHS, withMatch } from '@/utils/links'

type Running = { request: DeepRunRequest; matchLabel: string }

export function DeepRunProvider({ children }: { children: ReactNode }) {
  const { start, cancel, reset, ...stream } = useAnalyzeStream()
  const { isStreaming, error, errorCode, trace, narrativeSoFar, final, startedAt } = stream
  const [running, setRunning] = useState<Running | null>(null)
  const [alertWhenReady, setAlertWhenReady] = useState(true)
  const queryClient = useQueryClient()
  const { pathname } = useLocation()
  const navigate = useNavigate()

  const onEnd = useEffectEvent((analysisId: string | null) => {
    if (analysisId) void queryClient.invalidateQueries({ queryKey: ['analyses'] })
    if (!running || !alertWhenReady || pathname === PATHS.deep) return
    const { match_id, selection, bet_context } = running.request
    // The bet slip page shows the result of its own bets.
    if (bet_context && pathname === PATHS.slip) return
    const to = withMatch(PATHS.deep, match_id, { selection, analysis: analysisId })
    const id = notifications.show({
      color: analysisId ? 'ink' : 'red',
      title: analysisId ? 'The deep analysis is ready' : 'The deep analysis stopped',
      message: (
        // Messages are drawn outside the router, where its links do not work.
        <a
          href={to}
          onClick={(event) => {
            event.preventDefault()
            notifications.hide(id)
            void navigate(to)
          }}
        >
          {running.matchLabel}
        </a>
      ),
      autoClose: 15_000,
    })
  })
  useEffect(() => {
    if (final) onEnd(final.analysis_id)
    else if (error) onEnd(null)
  }, [final, error])

  // Leaving the app stops the analysis, on the server too.
  useEffect(() => cancel, [cancel])

  const value = useMemo<DeepRun>(
    () => ({
      isStreaming,
      error,
      errorCode,
      trace,
      narrativeSoFar,
      final,
      startedAt,
      request: running?.request ?? null,
      start: (request, matchLabel) => {
        setRunning({ request, matchLabel })
        start(request)
      },
      stop: cancel,
      clear: () => {
        setRunning(null)
        reset()
      },
      alertWhenReady,
      setAlertWhenReady,
    }),
    [
      isStreaming,
      error,
      errorCode,
      trace,
      narrativeSoFar,
      final,
      startedAt,
      running,
      start,
      cancel,
      reset,
      alertWhenReady,
    ],
  )
  return <DeepRunContext value={value}>{children}</DeepRunContext>
}
