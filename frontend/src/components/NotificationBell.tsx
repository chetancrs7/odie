import { ActionIcon, Indicator, Menu } from '@mantine/core'
import { IconBell } from '@tabler/icons-react'
import { Link } from 'react-router'

import { useAuth } from '@/auth/useAuth'
import { useChangeWatchlist, useNotifications } from '@/hooks/useWatchlist'
import { alertPath, alertText } from '@/utils/alerts'
import { formatDayTime, matchName, plural } from '@/utils/format'
import { PATHS } from '@/utils/links'

import { Glyph } from './icons'

const MAX_SHOWN = 10

/** The latest alerts. Guests have none. */
export function NotificationBell() {
  const { isOidcUser } = useAuth()
  const { data, isError } = useNotifications()
  const change = useChangeWatchlist()
  if (!isOidcUser) return null
  const unread = data?.unread_count ?? 0
  const items = data?.items.slice(0, MAX_SHOWN) ?? []

  return (
    <Menu position="bottom-end" width={340} shadow="md">
      <Menu.Target>
        <Indicator
          label={unread > 99 ? '99+' : unread}
          disabled={unread === 0}
          size={16}
          offset={5}
          styles={{ indicator: { color: 'var(--odie-text-on-ink)', fontSize: 11 } }}
        >
          <ActionIcon
            variant="subtle"
            color="gray"
            size={36}
            aria-label={unread ? `Alerts, ${unread} unread` : 'Alerts'}
          >
            <Glyph icon={IconBell} />
          </ActionIcon>
        </Indicator>
      </Menu.Target>
      <Menu.Dropdown mah={480} style={{ overflowY: 'auto' }}>
        <Menu.Label>Alerts</Menu.Label>
        {items.length === 0 && (
          <p className="t-small c-secondary" style={{ padding: '4px 12px 12px' }}>
            {data
              ? 'There are no alerts yet.'
              : isError
                ? 'The alerts could not be loaded.'
                : 'Loading alerts.'}
          </p>
        )}
        {items.map((alert) => (
          <Menu.Item
            key={alert.id}
            component={Link}
            to={alertPath(alert)}
            onClick={() => {
              if (!alert.read) change.mutate({ type: 'read', id: alert.id })
            }}
            rightSection={!alert.read && <span className="t-caption-strong">New</span>}
          >
            <span className={alert.read ? 't-small' : 't-small-strong'}>
              {matchName(alert.payload.match_label)}
            </span>
            <span className="t-caption c-secondary" style={{ display: 'block' }}>
              {alertText(alert)}
            </span>
            <span className="t-caption c-secondary">{formatDayTime(alert.created_at_iso)}</span>
          </Menu.Item>
        ))}
        <Menu.Divider />
        {unread > 0 && (
          <Menu.Item closeMenuOnClick={false} onClick={() => change.mutate({ type: 'read' })}>
            Mark {plural(unread, 'alert')} as read
          </Menu.Item>
        )}
        <Menu.Item component={Link} to={PATHS.watchlist}>
          Open the watchlist
        </Menu.Item>
      </Menu.Dropdown>
    </Menu>
  )
}
