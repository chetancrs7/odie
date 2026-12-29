import { ActionIcon, Drawer } from '@mantine/core'
import { useDisclosure } from '@mantine/hooks'
import {
  IconAdjustmentsHorizontal,
  IconBell,
  IconBolt,
  IconChartLine,
  IconHistory,
  type Icon,
  IconLayoutList,
  IconMenu2,
  IconMessageCircle,
  IconMessageQuestion,
  IconReceipt,
  IconShare2,
  IconStack2,
  IconTarget,
} from '@tabler/icons-react'
import { Link, NavLink } from 'react-router'

import { useNotifications } from '@/hooks/useWatchlist'
import { PATHS } from '@/utils/links'

import { Glyph } from './icons'
import { Logo, LogoIcon } from './Logo'
import classes from './Sidebar.module.css'

const GROUPS: { to: string; label: string; icon: Icon }[][] = [
  [
    { to: PATHS.board, label: 'Match board', icon: IconLayoutList },
    { to: PATHS.odds, label: 'Odds history', icon: IconChartLine },
  ],
  [
    { to: PATHS.quick, label: 'Quick analysis', icon: IconBolt },
    { to: PATHS.deep, label: 'Deep analysis', icon: IconStack2 },
    { to: PATHS.history, label: 'History', icon: IconHistory },
    { to: PATHS.shared, label: 'Shared report', icon: IconShare2 },
  ],
  [
    { to: PATHS.slip, label: 'Bet slip check', icon: IconReceipt },
    { to: PATHS.claim, label: 'Claim check', icon: IconMessageQuestion },
  ],
  [
    { to: PATHS.watchlist, label: 'Watchlist and alerts', icon: IconBell },
    { to: PATHS.feedback, label: 'Feedback', icon: IconMessageCircle },
    { to: PATHS.risk, label: 'Risk profile', icon: IconAdjustmentsHorizontal },
    { to: PATHS.calibration, label: 'Calibration', icon: IconTarget },
  ],
]

/** The menu. It shrinks to icons below 1,200 px, and opens from a bar at the top below 768 px. */
export function Sidebar() {
  const [isOpen, { open, close }] = useDisclosure(false)
  return (
    <>
      <div className={classes.phoneBar}>
        <Link to={PATHS.board} style={{ display: 'flex' }}>
          <Logo />
        </Link>
        <ActionIcon variant="subtle" color="gray" size={36} aria-label="Menu" onClick={open}>
          <Glyph icon={IconMenu2} />
        </ActionIcon>
      </div>
      <Drawer opened={isOpen} onClose={close} size={264} title={<Logo />} padding="md">
        <Navigation onNavigate={close} />
      </Drawer>
      <div className={classes.sidebar}>
        <Link to={PATHS.board} className={classes.logo}>
          <span className={classes.full}>
            <Logo />
          </span>
          <span className={classes.icon}>
            <LogoIcon />
          </span>
        </Link>
        <Navigation />
        <p className={`${classes.note} t-caption c-tertiary`}>
          Odie explains why prices move. It never places bets or tells you to.
        </p>
      </div>
    </>
  )
}

function Navigation({ onNavigate }: { onNavigate?: () => void }) {
  const unread = useNotifications().data?.unread_count ?? 0
  return (
    <nav aria-label="Main">
      {GROUPS.map((links) => (
        <div key={links[0]?.to} className={classes.group}>
          {links.map(({ to, label, icon }) => (
            <NavLink key={to} to={to} className={classes.link} title={label} onClick={onNavigate}>
              <Glyph icon={icon} />
              <span className={classes.label}>{label}</span>
              {to === PATHS.watchlist && unread > 0 && (
                <span className={`${classes.count} t-caption-strong`} title="New alerts">
                  {unread}
                </span>
              )}
            </NavLink>
          ))}
        </div>
      ))}
    </nav>
  )
}
