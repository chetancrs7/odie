import { Button } from '@mantine/core'
import { IconTarget } from '@tabler/icons-react'
import { Link } from 'react-router'

import type { CalibrationBucket, Verdict } from '@/api/types'
import { BucketBars, CalibrationChart } from '@/components/CalibrationCharts'
import { Glyph } from '@/components/icons'
import { PageSkeleton } from '@/components/LoadingStates'
import { QueryError } from '@/components/QueryError'
import { Card, Column, Columns, EmptyState, Page, Rows } from '@/components/ui'
import { VerdictBadge } from '@/components/VerdictBadge'
import { MAX_ANALYSES, useAnalyses } from '@/hooks/useAnalyses'
import { movedTowardUs, useOutcomes } from '@/hooks/useOutcomes'
import { useCalibration, useMarketReliability } from '@/hooks/useProfile'
import { matchName, plural } from '@/utils/format'
import { analysisPath, PATHS } from '@/utils/links'
import { MARKET_NAMES, SELECTION_INFO, isSelection } from '@/utils/selection'

import classes from './CalibrationPage.module.css'

// Each one takes several requests, so this only looks at the latest.
const ANALYSES_COMPARED = 20
const LATEST_SHOWN = 3
// A gap of this much is worth a sentence.
const CLEAR_GAP = 0.03

const percent = (value: number) => `${Math.round(value * 100)}%`

export default function CalibrationPage() {
  const { data, error, isFetching, refetch } = useCalibration()
  const estimates = data?.estimates
  const filled = estimates?.buckets.filter(({ count }) => count > 0) ?? []

  return (
    <Page
      title="Calibration"
      subtitle={
        estimates
          ? `How often your own estimates turned out right, ${plural(estimates.settled, 'finished match', 'finished matches')}`
          : 'How often your own estimates turned out right'
      }
    >
      {!data && !error && <PageSkeleton />}
      {!data && error && (
        <Card>
          <QueryError
            title="Your calibration could not be loaded"
            error={error}
            onRetry={() => void refetch()}
            isRetrying={isFetching}
          />
        </Card>
      )}
      {data && (
        <Columns side={500} gap={20}>
          <Card padding={23}>
            {filled.length > 0 ? (
              <Reliability buckets={filled} />
            ) : (
              <EmptyState
                icon={<Glyph icon={IconTarget} size={24} />}
                title="Your estimates will appear here"
                text={
                  data.estimates.pending > 0
                    ? `${plural(data.estimates.pending, 'estimate')} ${data.estimates.pending === 1 ? 'waits' : 'wait'} for the match to finish.`
                    : 'Add your own estimate when you start a deep analysis. Once the match is over, you see how close you were.'
                }
                action={
                  <Button component={Link} to={PATHS.deep} variant="default">
                    Start a deep analysis
                  </Button>
                }
              />
            )}
          </Card>
          <Column>
            <AfterTheVerdict />
            <ByMarket />
            {filled.length > 0 && <Insight buckets={filled} />}
            <LatestChecks />
          </Column>
        </Columns>
      )}
    </Page>
  )
}

/** The average of a value, where groups with more matches count more */
function weighted(buckets: CalibrationBucket[], value: (bucket: CalibrationBucket) => number) {
  const total = buckets.reduce((sum, { count }) => sum + count, 0)
  return total ? buckets.reduce((sum, one) => sum + value(one) * one.count, 0) / total : 0
}

function Reliability({ buckets }: { buckets: CalibrationBucket[] }) {
  const main = buckets.reduce((best, one) => (one.count > best.count ? one : best))
  return (
    <>
      <h2 className="t-page">
        When you say {percent(main.mean_estimate ?? 0)}, it happens{' '}
        {percent(main.actual_win_rate ?? 0)} of the time
      </h2>
      <p className="t-body c-secondary" style={{ margin: '4px 0 20px' }}>
        Each dot groups estimates of similar size. Dots on the line mean the estimate was right on
        average.
      </p>
      <CalibrationChart buckets={buckets} />
      <div style={{ marginTop: 20 }}>
        <BucketBars buckets={buckets} />
      </div>
    </>
  )
}

function Insight({ buckets }: { buckets: CalibrationBucket[] }) {
  const high = buckets.filter(({ mean_estimate }) => (mean_estimate ?? 0) >= 0.6)
  const group = high.length > 0 ? high : buckets
  const gap = weighted(
    group,
    ({ mean_estimate, actual_win_rate }) => (mean_estimate ?? 0) - (actual_win_rate ?? 0),
  )
  const points = Math.abs(gap * 100).toFixed(0)
  const name = high.length > 0 ? 'High estimates' : 'Your estimates'
  const where = high.length > 0 ? 'Above 60%, results' : 'Results'
  const isClear = Math.abs(gap) >= CLEAR_GAP
  return (
    <Card padding={19}>
      <h2 className="t-section">
        {isClear ? `${name} run too ${gap > 0 ? 'high' : 'low'}` : `${name} are about right`}
      </h2>
      <p className="t-body c-secondary" style={{ marginTop: 6 }}>
        {isClear
          ? `${where} come in about ${points} points ${gap > 0 ? 'lower' : 'higher'} than you said.`
          : `${where} come in close to what you said.`}{' '}
        With few matches, chance plays a large part.
      </p>
    </Card>
  )
}

const SCORED: Verdict[] = ['VALUE', 'TRAP_PASS', 'WAIT']

/** The user's latest analyses where the price moved, and whether it moved toward the estimate */
function useChecks() {
  const { data } = useAnalyses({ limit: MAX_ANALYSES })
  const items = (data?.items ?? [])
    .filter(({ depth_mode, selection }) => depth_mode === 'deep' && selection.startsWith('1x2'))
    .slice(0, ANALYSES_COMPARED)
  const outcomes = useOutcomes(items)
  return items.flatMap((item, index) => {
    const outcome = outcomes[index]
    const isToward = outcome ? movedTowardUs(outcome) : null
    return isToward === null ? [] : [{ item, isToward }]
  })
}

function AfterTheVerdict() {
  const results = useChecks()
  return (
    <Card padding="19px 19px 12px">
      <h2 className="t-section">After the verdict</h2>
      <p className="t-small c-secondary" style={{ marginTop: 4 }}>
        Share of your last {ANALYSES_COMPARED} deep analyses of a match result where the price moved
        toward our estimate by kick-off. Half would be chance.
      </p>
      <div className={classes.list}>
        <Rows>
          {SCORED.map((verdict) => {
            const group = results.filter(({ item }) => item.verdict === verdict)
            const share = group.filter(({ isToward }) => isToward).length / group.length
            return (
              <div key={verdict} className={classes.verdict}>
                <span>
                  <VerdictBadge verdict={verdict} />
                </span>
                {group.length > 0 ? (
                  <div className={classes.track}>
                    <div style={{ width: percent(share) }} />
                  </div>
                ) : (
                  <span className="t-small c-secondary">Nothing to score yet</span>
                )}
                <span className="t-strong">{group.length > 0 && percent(share)}</span>
                <span className="t-small c-secondary">
                  {plural(group.length, 'match', 'matches')}
                </span>
              </div>
            )
          })}
          <div className={classes.verdict}>
            <span>
              <VerdictBadge verdict="NO_SIGNAL" />
            </span>
            <span className="t-small c-secondary">Not scored</span>
            <span />
            <span />
          </div>
        </Rows>
      </div>
    </Card>
  )
}

function LatestChecks() {
  const results = useChecks()
  if (results.length === 0) return null
  return (
    <Card padding="19px 19px 8px">
      <h2 className="t-section">Latest checks</h2>
      <Rows>
        {results.slice(0, LATEST_SHOWN).map(({ item, isToward }) => (
          <div key={item.id} className={classes.row}>
            <Link
              to={analysisPath(item)}
              className="t-body truncate"
              style={{ textDecoration: 'none' }}
            >
              {matchName(item.match_label)}
            </Link>
            <VerdictBadge verdict={item.verdict} />
            <span className="t-small c-secondary">
              {isToward ? 'Moved toward us' : 'Moved away'}
            </span>
          </div>
        ))}
      </Rows>
    </Card>
  )
}

function ByMarket() {
  const { data } = useMarketReliability()
  const groups = data?.groups ?? []
  return (
    <Card padding="19px 19px 8px">
      <h2 className="t-section">By market</h2>
      <p className="t-small c-secondary" style={{ marginTop: 4 }}>
        Verdicts that you marked as wrong in your feedback.
      </p>
      <div className={classes.list}>
        <Rows>
          {groups.length === 0 && (
            <p className={`${classes.row} t-body c-secondary`}>You have not given feedback yet.</p>
          )}
          {groups.map(({ key, total, verdict_right_false: wrong }) => (
            <div key={key} className={classes.row}>
              <span className="t-body">
                {isSelection(key)
                  ? SELECTION_INFO[key].label
                  : ((MARKET_NAMES as Record<string, string>)[key] ?? key)}
              </span>
              <span className="t-strong">{wrong} wrong</span>
              <span className="t-small c-secondary">{plural(total, 'comment')}</span>
            </div>
          ))}
        </Rows>
      </div>
    </Card>
  )
}
