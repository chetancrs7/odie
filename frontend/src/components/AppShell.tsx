import { Outlet, ScrollRestoration } from 'react-router'

import { useAuth } from '@/auth/useAuth'
import { useHealthCheck } from '@/hooks/useHealthCheck'

import { ColdStartBanner } from './ColdStartBanner'
import { DeepRunProvider } from './DeepRunProvider'
import { Sidebar } from './Sidebar'
import { SkipToContent } from './SkipToContent'

// The router calls every page that was opened directly "default", and would scroll it to where
// the last one was. With a key of its own it starts at the top.
const FIRST_PAGE_KEY = `opened-${performance.timeOrigin}`

/** Around every page: the banner while the API is starting, and the scroll position */
export function AppFrame() {
  const { status, retry } = useHealthCheck()
  return (
    <>
      <SkipToContent />
      <ColdStartBanner status={status} onRetry={retry} />
      <Outlet />
      <ScrollRestoration getKey={({ key }) => (key === 'default' ? FIRST_PAGE_KEY : key)} />
    </>
  )
}

/** For the pages with the menu */
export function AppShell() {
  const { subject } = useAuth()
  return (
    // A new user must not see an analysis of the one before.
    <DeepRunProvider key={subject}>
      <div className="shell">
        <Sidebar />
        <Outlet />
      </div>
    </DeepRunProvider>
  )
}
