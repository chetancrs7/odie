import { Button } from '@mantine/core'
import { IconBell, IconCheck } from '@tabler/icons-react'
import { Link, useLocation } from 'react-router'

import type { Selection } from '@/api/types'
import { loginPath } from '@/auth/next'
import { useAuth } from '@/auth/useAuth'
import { useChangeWatchlist, useWatchlist } from '@/hooks/useWatchlist'

import { Glyph } from './icons'

type Props = { matchId: string; selection: Selection; label?: string }

/** Guests have no watchlist, so the button takes them to the sign-in page. */
export function WatchButton({ matchId, selection, label = 'Add to watchlist' }: Props) {
  const { isOidcUser } = useAuth()
  const { pathname, search } = useLocation()
  const { data, isPending } = useWatchlist()
  const change = useChangeWatchlist()
  const item = data?.items.find((one) => one.match_id === matchId && one.market === selection)

  if (!isOidcUser) {
    return (
      <Button
        component={Link}
        to={loginPath(pathname + search)}
        variant="default"
        leftSection={<Glyph icon={IconBell} size={16} />}
        title="Needs an account"
      >
        {label}
      </Button>
    )
  }
  return (
    <Button
      variant="default"
      leftSection={<Glyph icon={item ? IconCheck : IconBell} size={16} />}
      loading={change.isPending}
      disabled={isPending}
      aria-pressed={item !== undefined}
      onClick={() =>
        change.mutate(
          item
            ? { type: 'remove', id: item.id }
            : { type: 'add', item: { match_id: matchId, market: selection } },
        )
      }
    >
      {item ? 'On your watchlist' : label}
    </Button>
  )
}
