import { ActionIcon, Avatar, Button, Group, Menu, Text, Tooltip } from '@mantine/core'
import { Bell, LogIn, LogOut, Menu as MenuIcon, User } from 'lucide-react'
import { useState } from 'react'
import { Link, NavLink, useLocation, useNavigate } from 'react-router'

import { useAuth } from '@/auth/useAuth'
import { showError } from '@/lib/notify'

import classes from './HeaderNav.module.css'
import { LogoMark } from './Logo'

const LINKS = [
  { to: '/dashboard', label: 'Dashboard' },
  { to: '/history', label: 'History' },
  { to: '/how-it-works', label: 'How it works' },
]
const SETTINGS = { to: '/settings', label: 'Settings' }

export function HeaderNav() {
  const { isOidcUser } = useAuth()
  const links = isOidcUser ? [...LINKS, SETTINGS] : LINKS

  return (
    <Group h={60} px="md" justify="space-between" wrap="nowrap">
      <Group gap="lg" wrap="nowrap">
        <Link to="/" className={classes.brand}>
          <LogoMark />
          Odie
        </Link>
        <Group component="nav" aria-label="Main" gap={4} wrap="nowrap" visibleFrom="sm">
          {links.map(({ to, label }) => (
            <NavLink key={to} to={to} className={classes.link}>
              {label}
            </NavLink>
          ))}
        </Group>
      </Group>

      <Group gap="xs" wrap="nowrap">
        <NotificationBellPlaceholder />
        <UserMenu />
        <Menu position="bottom-end" width={200}>
          <Menu.Target>
            <ActionIcon hiddenFrom="sm" variant="subtle" color="gray" size="lg" aria-label="Pages">
              <MenuIcon size={20} />
            </ActionIcon>
          </Menu.Target>
          <Menu.Dropdown>
            {links.map(({ to, label }) => (
              <Menu.Item key={to} component={Link} to={to}>
                {label}
              </Menu.Item>
            ))}
          </Menu.Dropdown>
        </Menu>
      </Group>
    </Group>
  )
}

function NotificationBellPlaceholder() {
  return (
    <Tooltip label="Notifications arrive in the next update">
      {/* data-disabled instead of disabled, which would also turn off the tooltip */}
      <ActionIcon
        variant="subtle"
        color="gray"
        size="lg"
        aria-label="Notifications"
        aria-disabled="true"
        data-disabled
      >
        <Bell size={18} />
      </ActionIcon>
    </Tooltip>
  )
}

function UserMenu() {
  const auth = useAuth()
  const navigate = useNavigate()
  const location = useLocation()
  const [isStarting, setIsStarting] = useState(false)

  const signIn = () => {
    const isPublic = ['/', '/login', '/how-it-works'].includes(location.pathname)
    void auth.signIn(isPublic ? '/dashboard' : location.pathname + location.search)
  }
  const signOut = async () => {
    const wasGuest = auth.isGuest
    await auth.signOut()
    if (wasGuest) await navigate('/login')
  }
  const startGuest = async () => {
    setIsStarting(true)
    try {
      await auth.startGuest()
      await navigate('/dashboard')
    } catch (error) {
      showError(error, 'Cannot start guest mode')
    } finally {
      setIsStarting(false)
    }
  }

  const name = auth.isGuest ? 'Guest' : (auth.displayName ?? auth.subject)
  return (
    <Menu position="bottom-end" width={240}>
      <Menu.Target>
        {auth.isAuthenticated ? (
          <ActionIcon variant="transparent" size="lg" radius="xl" aria-label="Account">
            <Avatar color="teal.4" radius="xl" size={32}>
              {name?.charAt(0).toUpperCase()}
            </Avatar>
          </ActionIcon>
        ) : (
          <Button
            variant="default"
            size="xs"
            leftSection={<User size={14} />}
            loading={auth.isLoading || isStarting}
          >
            Sign in
          </Button>
        )}
      </Menu.Target>
      <Menu.Dropdown>
        {auth.isAuthenticated && (
          <>
            <Menu.Label>
              <Text size="sm" c="var(--mantine-color-text)" truncate>
                {name}
              </Text>
              <Text size="xs" className="mono" truncate title={auth.subject ?? undefined}>
                {auth.subject}
              </Text>
            </Menu.Label>
            <Menu.Divider />
          </>
        )}
        {!auth.isOidcUser && (
          <Menu.Item leftSection={<LogIn size={14} />} disabled={!auth.canSignIn} onClick={signIn}>
            Sign in with account
          </Menu.Item>
        )}
        {auth.isAuthenticated ? (
          <Menu.Item leftSection={<LogOut size={14} />} onClick={() => void signOut()}>
            Sign out
          </Menu.Item>
        ) : (
          <Menu.Item leftSection={<User size={14} />} onClick={() => void startGuest()}>
            Continue as Guest
          </Menu.Item>
        )}
      </Menu.Dropdown>
    </Menu>
  )
}
