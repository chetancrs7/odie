import { type ReactNode, useEffect, useEffectEvent, useState } from 'react'
import { useParams } from 'react-router'

import { ApiError } from '@/api/errors'
import type { AnalysisOut } from '@/api/types'
import { useAuth } from '@/auth/useAuth'
import { PageSkeleton } from '@/components/LoadingStates'
import { PublicPage } from '@/components/PublicPage'
import { QueryError } from '@/components/QueryError'
import { ReportView } from '@/components/ReportView'
import { Card, EmptyState } from '@/components/ui'
import { useDocumentMeta } from '@/hooks/useDocumentMeta'
import { useMatchDetail } from '@/hooks/useMatchDetail'
import { useMatchOdds } from '@/hooks/useMatchOdds'
import { useShareReport } from '@/hooks/useReport'
import { logger } from '@/logger'
import { formatDayTime, formatPrice, lowerDay, matchName } from '@/utils/format'
import { isWithoutText } from '@/utils/report'
import { VERDICTS } from '@/utils/verdicts'
import { averagePrice, type PriceSeries } from '@/utils/prices'

import classes from './ReportPage.module.css'

/** A report that anyone with the link can read. It has no menu, only the way to Odie. */
export default function ReportPage() {
  const { shareToken = '' } = useParams()
  const { data, error, isFetching, refetch } = useShareReport(shareToken)
  useDocumentMeta({
    title: data
      ? `${matchName(data.match_label)}: ${VERDICTS[data.verdict].label} · Odie`
      : 'Shared report · Odie',
    description:
      data && !isWithoutText(data.report) ? data.report.summary?.slice(0, 160) : undefined,
    url: window.location.origin + window.location.pathname,
  })
  const isMissing = error instanceof ApiError && error.status === 404

  return (
    <PublicPage note="Shared report">
      {data && <SharedReport analysis={data} />}
      {!data && !error && <PageSkeleton />}
      {!data && error && (
        <Card>
          {isMissing ? (
            <EmptyState
              title="This report does not exist or was deleted"
              text="Its owner may also have replaced the link."
            />
          ) : (
            <QueryError
              title="The report could not be loaded"
              error={error}
              onRetry={() => void refetch()}
              isRetrying={isFetching}
            />
          )}
        </Card>
      )}
    </PublicPage>
  )
}

function SharedReport({ analysis }: { analysis: AnalysisOut }) {
  const { series, kickoff, isFailed } = useVisitorOdds(analysis)
  return (
    <>
      <div className={`${classes.snapshot} t-small c-secondary`}>
        <p className="t-small-strong c-primary">
          This is a snapshot from {lowerDay(formatDayTime(analysis.created_at_iso))}.
        </p>
        <p>{isFailed ? 'The current prices could not be loaded.' : priceSince(series, analysis)}</p>
      </div>
      <ReportView analysis={analysis} kickoff={kickoff} series={series} isPageTitle />
      <Card padding={19}>
        <h2 className="t-section">About this report</h2>
        <p className="t-body c-secondary" style={{ marginTop: 8 }}>
          Odie compares bookmaker prices with its own estimate and explains why prices move. It
          never places bets, and this report is not betting advice. You must be 18 or older to use
          Odie.
        </p>
      </Card>
    </>
  )
}

function priceSince(series: PriceSeries[], { created_at_iso }: AnalysisOut): ReactNode {
  const [then, now] = [averagePrice(series, Date.parse(created_at_iso)), averagePrice(series)]
  if (now === null) return null
  if (then === null) return `The average price is now ${formatPrice(now)}.`
  if (Math.abs(now - then) < 0.005) {
    return `The average price has not changed since. It is still ${formatPrice(now)}.`
  }
  return `The average price has moved since, from ${formatPrice(then)} to ${formatPrice(now)}.`
}

/**
 * The report itself is public, but the odds need a token. Visitors without one become guests,
 * the same as on the sign-in page.
 */
function useVisitorOdds({ match_id, selection }: AnalysisOut) {
  const { isLoading: isAuthLoading, isAuthenticated, startGuest } = useAuth()
  const [hasNoToken, setHasNoToken] = useState(false)

  // Runs once and not after signing out, which would start a new session right away.
  const ensureToken = useEffectEvent(() => {
    if (isAuthenticated) return
    startGuest().catch((error: unknown) => {
      logger.warn('no guest session for the odds', error)
      setHasNoToken(true)
    })
  })
  useEffect(() => {
    if (!isAuthLoading) ensureToken()
  }, [isAuthLoading])

  const query = useMatchOdds(isAuthenticated ? match_id : undefined)
  const { data: match } = useMatchDetail(isAuthenticated ? match_id : null)
  return {
    series: query.prices[selection],
    kickoff: match?.kickoff_iso,
    isFailed: hasNoToken || query.isError,
  }
}
