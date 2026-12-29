import { createBrowserRouter, Navigate, type RouteObject } from 'react-router'

import { AppFrame, AppShell } from '@/components/AppShell'
import { PATHS } from '@/utils/links'

import AuthCallbackPage from './AuthCallbackPage'
import BoardPage from './BoardPage'
import CalibrationPage from './CalibrationPage'
import ClaimPage from './ClaimPage'
import DeepPage from './DeepPage'
import FeedbackPage from './FeedbackPage'
import { RequireAuth, RequireUser } from './guards'
import HistoryPage from './HistoryPage'
import HowItWorksPage from './HowItWorksPage'
import LoginPage from './LoginPage'
import NotFoundPage from './NotFoundPage'
import OddsPage from './OddsPage'
import QuickPage from './QuickPage'
import ReportPage from './ReportPage'
import RiskPage from './RiskPage'
import RouteErrorPage from './RouteErrorPage'
import SharedPage from './SharedPage'
import SlipPage from './SlipPage'
import WatchlistPage from './WatchlistPage'

export const routes: RouteObject[] = [
  {
    element: <AppFrame />,
    errorElement: <RouteErrorPage />,
    children: [
      { path: '/', element: <Navigate to={PATHS.board} replace /> },
      { path: PATHS.login, element: <LoginPage /> },
      { path: '/callback', element: <AuthCallbackPage /> },
      { path: '/report/:shareToken', element: <ReportPage /> },
      { path: PATHS.howItWorks, element: <HowItWorksPage /> },
      {
        element: <RequireAuth />,
        children: [
          {
            element: <AppShell />,
            children: [
              { path: PATHS.board, element: <BoardPage /> },
              { path: PATHS.odds, element: <OddsPage /> },
              { path: PATHS.quick, element: <QuickPage /> },
              { path: PATHS.deep, element: <DeepPage /> },
              { path: PATHS.history, element: <HistoryPage /> },
              { path: PATHS.shared, element: <SharedPage /> },
              { path: PATHS.slip, element: <SlipPage /> },
              { path: PATHS.claim, element: <ClaimPage /> },
              {
                element: <RequireUser />,
                children: [
                  { path: PATHS.watchlist, element: <WatchlistPage /> },
                  { path: PATHS.feedback, element: <FeedbackPage /> },
                  { path: PATHS.risk, element: <RiskPage /> },
                  { path: PATHS.calibration, element: <CalibrationPage /> },
                ],
              },
            ],
          },
        ],
      },
      { path: '*', element: <NotFoundPage /> },
    ],
  },
]

export const router = createBrowserRouter(routes)
