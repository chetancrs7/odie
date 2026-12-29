import { type Mock, describe, expect, it, vi } from 'vitest'

import {
  errorResponse,
  guestTokenResponse,
  mockFetch,
  requests,
  signInAsGuest,
} from '@/test/helpers'

import { type AnalyzeStreamHandlers, streamAnalyze } from '../sse'
import type { AnalyzeRequest } from '../types'

const BODY: AnalyzeRequest = { match_id: 'm1', selection: '1x2_home', depth_mode: 'quick' }
const FINAL = { analysis_id: 'a1', verdict: 'WAIT' }

function event(name: string, data: unknown): string {
  return `event: ${name}\ndata: ${JSON.stringify(data)}\n\n`
}

// The real library reads these, so that the tests also cover how it is used.
function streamResponse(...chunks: string[]): Response {
  const stream = new ReadableStream<Uint8Array>({
    start(controller) {
      const encoder = new TextEncoder()
      chunks.forEach((chunk) => controller.enqueue(encoder.encode(chunk)))
      controller.close()
    },
  })
  return new Response(stream, { headers: { 'Content-Type': 'text/event-stream; charset=utf-8' } })
}

type MockHandlers = { [Name in keyof Required<AnalyzeStreamHandlers>]: Mock }

/** Runs a stream until it is over and returns the handlers. */
async function run(): Promise<MockHandlers> {
  const handlers = mockHandlers()
  streamAnalyze(BODY, handlers)
  await vi.waitFor(() => expect(handlers.onClose).toHaveBeenCalled())
  return handlers
}

function mockHandlers(): MockHandlers {
  return {
    onStarted: vi.fn(),
    onNodeStarted: vi.fn(),
    onNodeCompleted: vi.fn(),
    onToken: vi.fn(),
    onFinal: vi.fn(),
    onError: vi.fn(),
    onClose: vi.fn(),
  }
}

describe('streamAnalyze', () => {
  it('passes every event on, also when it arrives in pieces', async () => {
    signInAsGuest()
    const token = event('token', { text: 'Sharp money – ' })
    const fetch = mockFetch(
      streamResponse(
        event('started', { analysis_id: 'a1' }),
        event('node_started', { node: 'quant', label: 'Quant' }),
        event('node_completed', { node: 'quant', status: 'ok' }) + token.slice(0, 20),
        token.slice(20),
        event('final', FINAL),
      ),
    )
    const handlers = await run()
    expect(handlers.onStarted).toHaveBeenCalledWith({ analysis_id: 'a1' })
    expect(handlers.onNodeStarted).toHaveBeenCalledWith({ node: 'quant', label: 'Quant' })
    expect(handlers.onNodeCompleted).toHaveBeenCalledWith({ node: 'quant', status: 'ok' })
    expect(handlers.onToken).toHaveBeenCalledExactlyOnceWith({ text: 'Sharp money – ' })
    expect(handlers.onFinal).toHaveBeenCalledWith(FINAL)
    expect(handlers.onError).not.toHaveBeenCalled()

    expect(requests(fetch)).toEqual([['/api/v1/analyze/stream', 'Bearer old-token']])
    expect(fetch.mock.calls[0]?.[1]).toMatchObject({ method: 'POST', body: JSON.stringify(BODY) })
  })

  it('ignores heartbeats, unknown events and broken data', async () => {
    signInAsGuest()
    mockFetch(
      streamResponse(
        ': heartbeat\n\n',
        event('surprise', {}),
        'event: token\ndata: {broken\n\n',
        event('final', FINAL),
      ),
    )
    const { onClose, onFinal, ...others } = await run()
    expect(onClose).toHaveBeenCalledTimes(1)
    expect(onFinal).toHaveBeenCalledTimes(1)
    Object.values(others).forEach((handler) => expect(handler).not.toHaveBeenCalled())
  })

  it('reports an error event once and does not try again', async () => {
    signInAsGuest()
    const error = { message: 'graph failed', retryable: true }
    const fetch = mockFetch(streamResponse(event('error', error)))
    const handlers = await run()
    expect(handlers.onError).toHaveBeenCalledExactlyOnceWith(error)
    expect(fetch).toHaveBeenCalledTimes(1)
  })

  it('reports a stream that ends too early', async () => {
    signInAsGuest()
    const fetch = mockFetch(streamResponse(event('started', {})))
    const handlers = await run()
    expect(handlers.onError).toHaveBeenCalledExactlyOnceWith(
      expect.objectContaining({ retryable: true }),
    )
    expect(fetch).toHaveBeenCalledTimes(1)
  })

  it('reports a lost connection once and does not try again', async () => {
    signInAsGuest()
    vi.spyOn(console, 'warn').mockImplementation(() => undefined)
    const fetch = mockFetch(new TypeError('Failed to fetch'))
    const handlers = await run()
    expect(handlers.onError).toHaveBeenCalledExactlyOnceWith(
      expect.objectContaining({ retryable: true }),
    )
    expect(fetch).toHaveBeenCalledTimes(1)
  })

  it('reports why the API turned the request down', async () => {
    signInAsGuest()
    mockFetch(errorResponse(429, 'rate_limited', { 'Retry-After': '60' }))
    const handlers = await run()
    expect(handlers.onError).toHaveBeenCalledExactlyOnceWith({
      message: 'rate_limited message',
      retryable: false,
      cause: expect.objectContaining({ code: 'rate_limited', retryAfter: 60 }) as unknown,
    })
  })

  it('renews a rejected guest token', async () => {
    signInAsGuest()
    const fetch = mockFetch(
      errorResponse(401, 'unauthorized'),
      guestTokenResponse(),
      streamResponse(event('final', FINAL)),
    )
    const handlers = await run()
    expect(handlers.onFinal).toHaveBeenCalledTimes(1)
    expect(handlers.onError).not.toHaveBeenCalled()
    expect(requests(fetch).at(-1)).toEqual(['/api/v1/analyze/stream', 'Bearer new-token'])
  })

  it('stops the request and stays silent after an abort', async () => {
    signInAsGuest()
    let signal: AbortSignal | null | undefined
    vi.stubGlobal('fetch', (_url: string, init: RequestInit) => {
      signal = init.signal
      return new Promise(() => undefined)
    })
    const handlers = mockHandlers()
    const controller = streamAnalyze(BODY, handlers)
    await vi.waitFor(() => expect(signal).toBeDefined())
    controller.abort()
    expect(signal?.aborted).toBe(true)
    await new Promise((resolve) => setTimeout(resolve, 0))
    Object.values(handlers).forEach((handler) => expect(handler).not.toHaveBeenCalled())
  })
})
