import { AppShell as MantineAppShell, Box } from '@mantine/core'
import { Outlet, ScrollRestoration } from 'react-router'

import { useHealthCheck } from '@/hooks/useHealthCheck'

import { ColdStartBanner } from './ColdStartBanner'
import { DisclaimerFooter } from './DisclaimerFooter'
import { HeaderNav } from './HeaderNav'

const HEADER_HEIGHT = 60
const BANNER_HEIGHT = 44
// The router calls every page that was opened directly "default", and would scroll it to where
// the last one was. With a key of its own it starts at the top.
const FIRST_PAGE_KEY = `opened-${performance.timeOrigin}`

export function AppShell() {
  const { status, retry } = useHealthCheck()
  const hasBanner = status === 'waking' || status === 'down'
  const height = HEADER_HEIGHT + (hasBanner ? BANNER_HEIGHT : 0)

  return (
    <MantineAppShell header={{ height }}>
      <MantineAppShell.Header>
        <ColdStartBanner status={status} height={BANNER_HEIGHT} onRetry={retry} />
        <HeaderNav />
      </MantineAppShell.Header>
      <MantineAppShell.Main display="flex" style={{ flexDirection: 'column' }}>
        <Box flex={1}>
          <Outlet />
        </Box>
        <DisclaimerFooter />
      </MantineAppShell.Main>
      <ScrollRestoration getKey={({ key }) => (key === 'default' ? FIRST_PAGE_KEY : key)} />
    </MantineAppShell>
  )
}
