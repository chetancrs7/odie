import { act, renderHook } from '@testing-library/react'
import { beforeEach, expect, it, vi } from 'vitest'

import { ApiError } from '@/api/errors'
import { type AnalyzeStreamHandlers, streamAnalyze } from '@/api/sse'
import type { AnalyzeRequest, AnalyzeResponse } from '@/api/types'
import { useAnalyzeStream } from '@/hooks/useAnalyzeStream'

vi.mock('@/api/sse', () => ({ streamAnalyze: vi.fn() }))

const BODY: AnalyzeRequest = { match_id: 'm1', selection: '1x2_home', depth_mode: 'deep' }
const FINAL: AnalyzeResponse = {
  analysis_id: 'a1',
  share_token: 's1',
  verdict: 'WAIT',
  confidence: 0.6,
  ev_pct: 0.4,
  report: { narrative: 'The whole text' },
  trace: [{ node: 'quant', status: 'skipped', summary: 'no model' }],
  errors: [],
}

let handlers: AnalyzeStreamHandlers
let controller: AbortController
beforeEach(() => {
  vi.mocked(streamAnalyze).mockImplementation((_body, given) => {
    handlers = given
    controller = new AbortController()
    return controller
  })
})

function started() {
  const { result } = renderHook(() => useAnalyzeStream())
  act(() => result.current.start(BODY))
  return result
}

it('collects the steps and the text', () => {
  const result = started()
  expect(streamAnalyze).toHaveBeenCalledWith(BODY, expect.anything())
  expect(result.current.isStreaming).toBe(true)

  const node = { node: 'data_hunter', label: 'Fetching odds & news' }
  const startedAt = expect.any(Number) as number
  // A step that is already running is not added again.
  act(() => handlers.onNodeStarted?.(node))
  act(() => handlers.onNodeStarted?.(node))
  expect(result.current.trace).toEqual([{ ...node, status: 'running', startedAt }])

  const done = { node: 'data_hunter', duration_ms: 1200, status: 'ok', summary: '3 ticks' } as const
  act(() => handlers.onNodeCompleted?.(done))
  expect(result.current.trace).toEqual([{ ...node, ...done, startedAt }])

  // Never reported as started
  const extra = { node: 'no_signal', duration_ms: 5, status: 'ok', summary: '' } as const
  act(() => handlers.onNodeCompleted?.(extra))
  expect(result.current.trace).toHaveLength(2)

  act(() => {
    handlers.onToken?.({ text: 'Hello ' })
    handlers.onToken?.({ text: 'world' })
  })
  expect(result.current.narrativeSoFar).toBe('Hello world')
})

it('ends with the result', () => {
  const result = started()
  act(() => handlers.onFinal?.(FINAL))
  act(() => handlers.onClose?.())
  expect(result.current).toMatchObject({
    isStreaming: false,
    error: null,
    final: FINAL,
    trace: FINAL.trace,
    narrativeSoFar: 'The whole text',
  })
})

it('reports errors in words for the user', () => {
  const result = started()
  act(() => handlers.onError?.({ message: 'boom', retryable: false }))
  expect(result.current).toMatchObject({ isStreaming: false, error: 'boom' })

  const cause = new ApiError(429, 'rate_limited', 'Too many requests', null, 90)
  act(() => result.current.start(BODY))
  act(() => handlers.onError?.({ message: cause.message, retryable: false, cause }))
  expect(result.current.error).toBe('Rate limit reached. Try again in 90s.')
})

it('cancelling stops the request and keeps what has arrived', () => {
  const result = started()
  act(() => handlers.onToken?.({ text: 'Hello' }))
  act(() => result.current.cancel())
  expect(controller.signal.aborted).toBe(true)
  expect(result.current).toMatchObject({ isStreaming: false, narrativeSoFar: 'Hello' })
})

it('a new run starts from zero and stops the one before', () => {
  const result = started()
  const first = controller
  act(() => handlers.onToken?.({ text: 'Hello' }))
  act(() => result.current.start(BODY))
  expect(first.signal.aborted).toBe(true)
  expect(result.current).toMatchObject({ isStreaming: true, narrativeSoFar: '', trace: [] })
})
