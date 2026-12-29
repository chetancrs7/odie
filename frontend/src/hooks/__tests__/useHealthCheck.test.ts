import { act, renderHook } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'

import { jsonResponse } from '@/test/helpers'

import { useHealthCheck } from '../useHealthCheck'

const fetchMock = vi.fn<typeof fetch>()
const up = async () => jsonResponse({ status: 'ok', env: 'test' })
const down = async () => new Response('', { status: 500 })

const advance = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms))

beforeEach(() => {
  vi.useFakeTimers()
  fetchMock.mockReset()
  vi.stubGlobal('fetch', fetchMock)
})
afterEach(() => {
  vi.useRealTimers()
})

it('goes from checking to ok', async () => {
  fetchMock.mockImplementation(up)
  const { result } = renderHook(() => useHealthCheck())
  expect(result.current.status).toBe('checking')
  await advance(0)
  expect(result.current).toMatchObject({ status: 'ok', env: 'test' })
})

it('says that the API is waking when the first answer takes long', async () => {
  let answer: (response: Response) => void = () => undefined
  fetchMock.mockReturnValue(new Promise((resolve) => (answer = resolve)))
  const { result } = renderHook(() => useHealthCheck())
  await advance(1_900)
  expect(result.current.status).toBe('checking')
  // Still the first request
  await advance(50_000)
  expect(result.current.status).toBe('waking')
  expect(fetchMock).toHaveBeenCalledTimes(1)
  answer(await up())
  await advance(0)
  expect(result.current.status).toBe('ok')
})

it('tries again every 5 seconds until the API is up', async () => {
  fetchMock.mockImplementation(down)
  const { result } = renderHook(() => useHealthCheck())
  await advance(0)
  expect(result.current.status).toBe('waking')
  await advance(10_000)
  expect(fetchMock).toHaveBeenCalledTimes(3)
  fetchMock.mockImplementation(up)
  await advance(5_000)
  expect(result.current.status).toBe('ok')
})

it('can be told to try now', async () => {
  fetchMock.mockImplementation(down)
  const { result } = renderHook(() => useHealthCheck())
  await advance(0)
  fetchMock.mockImplementation(up)
  act(() => result.current.retry())
  await advance(0)
  expect(result.current.status).toBe('ok')
})

it('reports an API that stopped after two failures', async () => {
  fetchMock.mockImplementation(up)
  const { result } = renderHook(() => useHealthCheck())
  await advance(0)
  fetchMock.mockImplementation(down)
  await advance(30_000)
  expect(result.current.status).toBe('ok')
  await advance(5_000)
  expect(result.current.status).toBe('down')
})

it('stops after unmounting', async () => {
  fetchMock.mockImplementation(up)
  const { unmount } = renderHook(() => useHealthCheck())
  await advance(0)
  unmount()
  await advance(60_000)
  expect(fetchMock).toHaveBeenCalledTimes(1)
})
