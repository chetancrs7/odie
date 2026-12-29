import { useCallback, useEffect, useRef, useState } from 'react'

import { health } from '@/api/endpoints'

export type HealthStatus = 'checking' | 'ok' | 'waking' | 'down'

// The first request also waits for a stopped container to start.
const FIRST_TIMEOUT_MS = 60_000
const TIMEOUT_MS = 10_000
// An API that is up answers sooner, so that the banner does not flash on every visit.
const SLOW_AFTER_MS = 2_000
const RETRY_MS = 5_000
const POLL_MS = 30_000

/**
 * Watch whether the API is up. `waking` means that it has not answered yet since the page was
 * opened, `down` that it stopped answering. Pauses while the tab is hidden.
 */
export function useHealthCheck(): {
  status: HealthStatus
  env: string | null
  retry: () => void
} {
  const [status, setStatus] = useState<HealthStatus>('checking')
  const [apiEnv, setApiEnv] = useState<string | null>(null)
  const retryRef = useRef<() => void>(() => undefined)

  useEffect(() => {
    let request: AbortController | null = null
    let timer: ReturnType<typeof setTimeout> | undefined
    let timeoutMs = FIRST_TIMEOUT_MS
    let wasUp = false
    let failures = 0

    const schedule = (delayMs: number) => {
      clearTimeout(timer)
      if (!document.hidden) timer = setTimeout(() => void check(), delayMs)
    }

    const check = async () => {
      clearTimeout(timer)
      request?.abort()
      const current = new AbortController()
      request = current
      const slowTimer = setTimeout(() => {
        setStatus((previous) => (previous === 'checking' ? 'waking' : previous))
      }, SLOW_AFTER_MS)
      try {
        const answer = await health.check({ signal: current.signal, timeoutMs })
        if (current.signal.aborted) return
        wasUp = true
        failures = 0
        setApiEnv(answer.env ?? null)
        setStatus('ok')
        schedule(POLL_MS)
      } catch {
        if (current.signal.aborted) return
        failures += 1
        if (!wasUp) setStatus('waking')
        else if (failures >= 2) setStatus('down')
        schedule(RETRY_MS)
      } finally {
        clearTimeout(slowTimer)
        timeoutMs = TIMEOUT_MS
        if (request === current) request = null
      }
    }

    const onVisibilityChange = () => {
      if (document.hidden) clearTimeout(timer)
      else if (!request) void check()
    }

    retryRef.current = () => void check()
    document.addEventListener('visibilitychange', onVisibilityChange)
    void check()
    return () => {
      document.removeEventListener('visibilitychange', onVisibilityChange)
      clearTimeout(timer)
      request?.abort()
    }
  }, [])

  const retry = useCallback(() => retryRef.current(), [])
  return { status, env: apiEnv, retry }
}
