import { Button, Menu, Select, useMantineColorScheme } from '@mantine/core'
import { IconCheck, IconChevronDown, IconSearch, IconUserCircle } from '@tabler/icons-react'
import { Link, useLocation, useNavigate } from 'react-router'

import { loginPath } from '@/auth/next'
import { useAuth } from '@/auth/useAuth'
import { useUpcomingMatches } from '@/hooks/useMatchesList'
import { formatDayTime } from '@/utils/format'
import { PATHS, withMatch } from '@/utils/links'

import { Glyph } from './icons'
import { NotificationBell } from './NotificationBell'
import classes from './TopBarTools.module.css'

const SCHEMES = [
  { value: 'auto', label: 'Same as device' },
  { value: 'light', label: 'Light' },
  { value: 'dark', label: 'Dark' },
] as const

export function TopBarTools() {
  return (
    <div className={classes.tools}>
      <MatchSearch />
      <span className={classes.divider} />
      <NotificationBell />
      <Account />
    </div>
  )
}

function MatchSearch() {
  const { data } = useUpcomingMatches()
  const navigate = useNavigate()
  return (
    <Select
      className={classes.search}
      aria-label="Search team or league"
      placeholder="Search team or league"
      size="sm"
      searchable
      value={null}
      limit={20}
      nothingFoundMessage={data ? 'No upcoming match found' : 'Loading matches'}
      leftSection={<Glyph icon={IconSearch} size={16} />}
      rightSection={<span />}
      comboboxProps={{ width: 320, position: 'bottom-end' }}
      data={data?.items.map((match) => ({
        value: match.id,
        label: `${match.home_team} v ${match.away_team}, ${match.league}, ${formatDayTime(match.kickoff_iso)}`,
      }))}
      onChange={(id) => id && void navigate(withMatch(PATHS.board, id))}
    />
  )
}

function initials(name: string): string {
  const words = name.split(/[\s.@_-]+/).filter(Boolean)
  return words
    .slice(0, 2)
    .map((word) => word.charAt(0).toUpperCase())
    .join('')
}

function Account() {
  const auth = useAuth()
  const navigate = useNavigate()
  const { pathname, search } = useLocation()
  const { colorScheme, setColorScheme } = useMantineColorScheme()
  const name = auth.displayName ?? 'Your account'

  const signOut = async () => {
    const wasGuest = auth.isGuest
    await auth.signOut()
    if (wasGuest) await navigate(PATHS.login)
  }

  return (
    <>
      <Menu position="bottom-end" width={200}>
        <Menu.Target>
          <button type="button" className={classes.account} aria-label="Account">
            {auth.isOidcUser ? (
              <>
                <span className={`${classes.avatar} t-caption-strong`}>{initials(name)}</span>
                <span className="t-small-medium">{name}</span>
                <Glyph icon={IconChevronDown} size={16} />
              </>
            ) : (
              <>
                <Glyph icon={IconUserCircle} />
                <span className="t-small-medium c-secondary">
                  {auth.isGuest ? 'Browsing as guest' : 'Not signed in'}
                </span>
              </>
            )}
          </button>
        </Menu.Target>
        <Menu.Dropdown>
          <Menu.Label>Appearance</Menu.Label>
          {SCHEMES.map(({ value, label }) => (
            <Menu.Item
              key={value}
              aria-current={colorScheme === value}
              rightSection={colorScheme === value && <Glyph icon={IconCheck} size={16} />}
              onClick={() => setColorScheme(value)}
            >
              {label}
            </Menu.Item>
          ))}
          <Menu.Divider />
          <Menu.Item component={Link} to={PATHS.howItWorks}>
            How Odie works
          </Menu.Item>
          {auth.isAuthenticated && <Menu.Item onClick={() => void signOut()}>Sign out</Menu.Item>}
        </Menu.Dropdown>
      </Menu>
      {!auth.isOidcUser && (
        <Button component={Link} to={loginPath(pathname + search)} variant="default">
          Sign in
        </Button>
      )}
    </>
  )
}
