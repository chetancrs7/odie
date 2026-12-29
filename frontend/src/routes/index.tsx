import { createBrowserRouter, type RouteObject } from 'react-router'

import { AppShell } from '@/components/AppShell'

import AuthCallbackPage from './AuthCallbackPage'
import CalibrationPage from './CalibrationPage'
import DashboardPage from './DashboardPage'
import { RequireAuth, RequireUser } from './guards'
import HistoryPage from './HistoryPage'
import HowItWorksPage from './HowItWorksPage'
import LandingPage from './LandingPage'
import LoginPage from './LoginPage'
import MatchAnalysisPage from './MatchAnalysisPage'
import NotFoundPage from './NotFoundPage'
import ReportPage from './ReportPage'
import RouteErrorPage from './RouteErrorPage'
import SettingsPage from './SettingsPage'
import WatchlistPage from './WatchlistPage'

export const routes: RouteObject[] = [
  {
    path: '/',
    element: <AppShell />,
    errorElement: <RouteErrorPage />,
    children: [
      { index: true, element: <LandingPage /> },
      { path: 'how-it-works', element: <HowItWorksPage /> },
      { path: 'login', element: <LoginPage /> },
      { path: 'callback', element: <AuthCallbackPage /> },
      { path: 'report/:shareToken', element: <ReportPage /> },
      {
        element: <RequireAuth />,
        children: [
          { path: 'dashboard', element: <DashboardPage /> },
          { path: 'match/:matchId', element: <MatchAnalysisPage /> },
          { path: 'history', element: <HistoryPage /> },
        ],
      },
      {
        element: <RequireUser />,
        children: [
          { path: 'watchlist', element: <WatchlistPage /> },
          { path: 'calibration', element: <CalibrationPage /> },
          { path: 'settings', element: <SettingsPage /> },
        ],
      },
      { path: '*', element: <NotFoundPage /> },
    ],
  },
]

export const router = createBrowserRouter(routes)
