import { skipToken, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { notifications, watchlist } from '@/api/endpoints'
import { ApiError } from '@/api/errors'
import type { WatchlistItemIn, WatchlistItemUpdate } from '@/api/types'
import { useAuth } from '@/auth/useAuth'
import { showError } from '@/lib/notify'

const NOTIFICATIONS_EVERY_MS = 60_000

/** Only signed-in users have a watchlist. */
export function useWatchlist() {
  const { isOidcUser, subject } = useAuth()
  return useQuery({
    queryKey: ['watchlist', subject],
    queryFn: isOidcUser ? ({ signal }) => watchlist.list(signal) : skipToken,
  })
}

export function useNotifications() {
  const { isOidcUser, subject } = useAuth()
  return useQuery({
    queryKey: ['notifications', subject],
    queryFn: isOidcUser ? ({ signal }) => notifications.list({ limit: 20 }, signal) : skipToken,
    refetchInterval: NOTIFICATIONS_EVERY_MS,
    refetchOnWindowFocus: true,
  })
}

type Change =
  | { type: 'add'; item: WatchlistItemIn }
  | { type: 'remove'; id: number }
  | { type: 'update'; ids: number[]; values: WatchlistItemUpdate }
  /** Without an ID, all of them */
  | { type: 'read'; id?: number }

/** If the match is followed already, as after a change in another tab, that entry is updated. */
async function follow({ match_id, market, ...values }: WatchlistItemIn): Promise<void> {
  try {
    await watchlist.create({ match_id, market, ...values })
  } catch (error) {
    if (!(error instanceof ApiError) || error.status !== 409) throw error
    const { details } = error
    const id = details && !Array.isArray(details) ? details.watchlist_id : null
    if (typeof id === 'number' && Object.keys(values).length > 0) await watchlist.update(id, values)
  }
}

async function apply(change: Change): Promise<void> {
  switch (change.type) {
    case 'add':
      return follow(change.item)
    case 'remove':
      return watchlist.delete(change.id)
    case 'update':
      await Promise.all(change.ids.map((id) => watchlist.update(id, change.values)))
      return
    case 'read':
      await (change.id === undefined
        ? notifications.markAllRead()
        : notifications.markRead(change.id))
  }
}

/** Every change to the watchlist and its alerts */
export function useChangeWatchlist() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: apply,
    onError: (error) => showError(error, 'The change was not saved'),
    onSettled: () =>
      Promise.all([
        queryClient.invalidateQueries({ queryKey: ['watchlist'] }),
        queryClient.invalidateQueries({ queryKey: ['notifications'] }),
      ]),
  })
}
