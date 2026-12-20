import { MantineProvider } from '@mantine/core'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { createBrowserRouter, RouterProvider } from 'react-router'

import { Home } from './routes/Home'
import { colorScheme, theme } from './theme/mantine-theme'

// Created once at module level so re-renders never reset the cache or router.
const queryClient = new QueryClient()
const router = createBrowserRouter([{ path: '/', element: <Home /> }])

export function App() {
  return (
    <MantineProvider theme={theme} defaultColorScheme={colorScheme}>
      <QueryClientProvider client={queryClient}>
        <RouterProvider router={router} />
      </QueryClientProvider>
    </MantineProvider>
  )
}
