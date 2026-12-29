import { EventStreamContentType, fetchEventSource } from '@microsoft/fetch-event-source'

import { logger } from '@/logger'

import { buildApiUrl, withAuth } from './client'
import { ApiError, networkError, readApiError } from './errors'
import type { AnalyzeRequest, AnalyzeStreamEvent } from './types'

type EventData<Name extends AnalyzeStreamEvent['event']> = Extract<
  AnalyzeStreamEvent,
  { event: Name }
>['data']

/** `cause` has the code and the waiting time if the API turned the request down. */
export type StreamError = EventData<'error'> & { cause?: ApiError }

export type AnalyzeStreamHandlers = {
  onStarted?: (data: EventData<'started'>) => void
  onNodeStarted?: (data: EventData<'node_started'>) => void
  onNodeCompleted?: (data: EventData<'node_completed'>) => void
  onToken?: (data: EventData<'token'>) => void
  onFinal?: (data: EventData<'final'>) => void
  /** Called at most once, and never after onFinal. */
  onError?: (error: StreamError) => void
  /** The stream is over, successful or not. Not called after an abort. */
  onClose?: () => void
}

const EVENT_NAMES: readonly string[] = [
  'started',
  'node_started',
  'node_completed',
  'token',
  'final',
  'error',
] satisfies AnalyzeStreamEvent['event'][]

/** Return null for heartbeats, unknown events and data that is not JSON. */
function parseEvent(name: string, data: string): AnalyzeStreamEvent | null {
  if (!data || !EVENT_NAMES.includes(name)) return null
  try {
    return { event: name, data: JSON.parse(data) as unknown } as AnalyzeStreamEvent
  } catch {
    return null
  }
}

/**
 * Run an analysis and report its progress. The stream is never resumed or repeated, because
 * every request starts a new analysis. Aborting it also stops the analysis on the server.
 */
export function streamAnalyze(
  body: AnalyzeRequest,
  handlers: AnalyzeStreamHandlers,
): AbortController {
  const controller = new AbortController()
  const { signal } = controller
  let isDone = false

  const fail = (error: StreamError) => {
    if (isDone || signal.aborted) return
    isDone = true
    handlers.onError?.(error)
  }

  const handle = (message: AnalyzeStreamEvent) => {
    switch (message.event) {
      case 'started':
        return handlers.onStarted?.(message.data)
      case 'node_started':
        return handlers.onNodeStarted?.(message.data)
      case 'node_completed':
        return handlers.onNodeCompleted?.(message.data)
      case 'token':
        return handlers.onToken?.(message.data)
      case 'final':
        isDone = true
        return handlers.onFinal?.(message.data)
      case 'error':
        return fail(message.data)
    }
  }

  const open = (token: string) =>
    fetchEventSource(buildApiUrl('/api/v1/analyze/stream'), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
      body: JSON.stringify(body),
      signal,
      // Otherwise the library starts over when the user comes back to the tab.
      openWhenHidden: true,
      async onopen(response) {
        if (!response.ok) throw await readApiError(response)
        if (!response.headers.get('Content-Type')?.startsWith(EventStreamContentType)) {
          throw new ApiError(0, 'invalid_response', 'The API sent an unexpected answer.')
        }
      },
      onmessage({ event, data }) {
        const message = parseEvent(event, data)
        if (message && !isDone && !signal.aborted) handle(message)
      },
      onerror(error: unknown) {
        // The library tries again unless this throws.
        throw error
      },
    })

  const run = async () => {
    try {
      await withAuth(async (token) => {
        if (!signal.aborted) await open(token)
      })
      fail({ message: 'The connection closed before the analysis was done.', retryable: true })
    } catch (error) {
      if (!(error instanceof ApiError)) logger.warn('stream failed', error)
      const cause = error instanceof ApiError ? error : networkError()
      fail({
        message: cause.message,
        retryable: cause.status === 0 || cause.status >= 500,
        cause,
      })
    }
    if (!signal.aborted) handlers.onClose?.()
  }
  void run()

  return controller
}
