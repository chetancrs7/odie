import { useCallback, useRef, useState } from 'react'

import { streamAnalyze } from '@/api/sse'
import type { AnalyzeRequest, AnalyzeResponse } from '@/api/types'
import { errorMessage } from '@/lib/notify'
import type { TraceItem } from '@/utils/report'

export type AnalyzeStreamState = {
  isStreaming: boolean
  error: string | null
  /** The API's code for the error, such as "rate_limited" */
  errorCode: string | null
  trace: TraceItem[]
  narrativeSoFar: string
  final: AnalyzeResponse | null
  startedAt: number | null
}

const INITIAL: AnalyzeStreamState = {
  isStreaming: false,
  error: null,
  errorCode: null,
  trace: [],
  narrativeSoFar: '',
  final: null,
  startedAt: null,
}

/** Runs one analysis at a time and collects its progress. */
export function useAnalyzeStream() {
  const [state, setState] = useState(INITIAL)
  const controllerRef = useRef<AbortController | null>(null)

  const start = useCallback((body: AnalyzeRequest) => {
    controllerRef.current?.abort()
    setState({ ...INITIAL, isStreaming: true, startedAt: Date.now() })

    controllerRef.current = streamAnalyze(body, {
      onNodeStarted: ({ node, label }) =>
        setState((s) =>
          s.trace.some((item) => item.node === node && item.status === 'running')
            ? s
            : {
                ...s,
                trace: [...s.trace, { node, label, status: 'running', startedAt: Date.now() }],
              },
        ),
      onNodeCompleted: (done) => setState((s) => ({ ...s, trace: completeNode(s.trace, done) })),
      onToken: ({ text }) => setState((s) => ({ ...s, narrativeSoFar: s.narrativeSoFar + text })),
      onFinal: (final) =>
        setState((s) => ({
          ...s,
          isStreaming: false,
          error: null,
          trace: final.trace,
          narrativeSoFar: final.report.narrative ?? s.narrativeSoFar,
          final,
        })),
      onError: ({ message, cause }) =>
        setState((s) => ({
          ...s,
          isStreaming: false,
          error: cause ? errorMessage(cause) : message,
          errorCode: cause?.code ?? null,
        })),
      onClose: () => setState((s) => (s.isStreaming ? { ...s, isStreaming: false } : s)),
    })
  }, [])

  /** Also stops the analysis on the server. What has arrived so far stays. */
  const cancel = useCallback(() => {
    controllerRef.current?.abort()
    controllerRef.current = null
    setState((s) => (s.isStreaming ? { ...s, isStreaming: false } : s))
  }, [])

  const reset = useCallback(() => {
    controllerRef.current?.abort()
    setState(INITIAL)
  }, [])

  return { ...state, start, cancel, reset }
}

function completeNode(trace: TraceItem[], done: TraceItem): TraceItem[] {
  const index = trace.findIndex((item) => item.node === done.node && item.status === 'running')
  // Some nodes finish without having reported their start.
  if (index === -1) return [...trace, done]
  return trace.map((item, i) => (i === index ? { ...item, ...done } : item))
}
