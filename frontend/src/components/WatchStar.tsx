import { ActionIcon } from '@mantine/core'
import { IconStar, IconStarFilled } from '@tabler/icons-react'

import type { Selection } from '@/api/types'
import { useAuth } from '@/auth/useAuth'
import { useWatchlist } from '@/hooks/useWatchlist'

import { Glyph } from './icons'
import { Unavailable } from './ui'
import { WatchPopover } from './WatchPopover'

type Props = { matchId: string; selection: Selection; name: string }

export function WatchStar({ matchId, selection, name }: Props) {
  const { isOidcUser } = useAuth()
  const { data } = useWatchlist()
  const item = data?.items.find((one) => one.match_id === matchId && one.market === selection)

  if (!isOidcUser) {
    return (
      <Unavailable reason="Sign in to use the watchlist">
        <ActionIcon variant="transparent" size={28} disabled aria-label={`Follow ${name}`}>
          <Glyph icon={IconStar} size={16} />
        </ActionIcon>
      </Unavailable>
    )
  }
  return (
    <WatchPopover matchId={matchId} selection={selection} item={item}>
      {(toggle) => (
        <ActionIcon
          variant="subtle"
          color="gray"
          size={28}
          disabled={!data}
          aria-label={`Follow ${name}`}
          aria-pressed={item !== undefined}
          onClick={toggle}
        >
          <Glyph icon={item ? IconStarFilled : IconStar} size={16} />
        </ActionIcon>
      )}
    </WatchPopover>
  )
}
