import { MantineProvider } from '@mantine/core'
import { Notifications } from '@mantine/notifications'
import { QueryClientProvider } from '@tanstack/react-query'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { RouterProvider } from 'react-router/dom'

import { OdieAuthProvider } from '@/auth/AuthProvider'
import { clearExpiredGuestSession } from '@/auth/guest'
import { ErrorBoundary } from '@/components/ErrorBoundary'
import { queryClient } from '@/config/queryClient'
import { router } from '@/routes'
import { cssVariablesResolver, theme } from '@/theme/mantine-theme'

export function renderApp(container: HTMLElement): void {
  clearExpiredGuestSession()
  createRoot(container).render(
    <StrictMode>
      <MantineProvider
        theme={theme}
        cssVariablesResolver={cssVariablesResolver}
        defaultColorScheme="auto"
      >
        <Notifications position="top-right" />
        <ErrorBoundary>
          <QueryClientProvider client={queryClient}>
            <OdieAuthProvider>
              <RouterProvider router={router} />
            </OdieAuthProvider>
          </QueryClientProvider>
        </ErrorBoundary>
      </MantineProvider>
    </StrictMode>,
  )
}
