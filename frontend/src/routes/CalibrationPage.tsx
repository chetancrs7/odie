import { Button, SegmentedControl } from '@mantine/core'
import { IconTarget } from '@tabler/icons-react'
import { useState } from 'react'
import { Link } from 'react-router'

import type {
  CalibrationBucket,
  CalibrationEstimates,
  CalibrationFeedbackSummary,
  Verdict,
} from '@/api/types'
import { BucketBars, CalibrationChart } from '@/components/CalibrationCharts'
import { Glyph } from '@/components/icons'
import { PageSkeleton } from '@/components/LoadingStates'
import { QueryError } from '@/components/QueryError'
import {
  Card,
  Column,
  Columns,
  EmptyState,
  Figures,
  Page,
  Rows,
  SectionTitle,
} from '@/components/ui'
import ui from '@/components/ui.module.css'
import { VerdictBadge } from '@/components/VerdictBadge'
import { MAX_ANALYSES, useAnalyses } from '@/hooks/useAnalyses'
import { movedTowardUs, useOutcomes } from '@/hooks/useOutcomes'
import { useCalibration, useReliability } from '@/hooks/useProfile'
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
          <Column>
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
            {data.estimates.total > 0 && (
              <Numbers
                estimates={data.estimates}
                buckets={filled}
                onRefresh={() => void refetch()}
                isRefreshing={isFetching}
              />
            )}
          </Column>
          <Column>
            <AfterTheVerdict />
            <YourFeedback feedback={data.feedback} />
            <RatedVerdicts />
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

type NumbersProps = {
  estimates: CalibrationEstimates
  buckets: CalibrationBucket[]
  onRefresh: () => void
  isRefreshing: boolean
}

function Numbers({ estimates, buckets, onRefresh, isRefreshing }: NumbersProps) {
  const { total, settled, pending, unmapped, brier_score: brier } = estimates
  const items = [
    { label: 'Estimates you made', value: total },
    { label: 'Match finished', value: settled },
    { label: 'Waiting for the result', value: pending },
    { label: 'Brier score', value: brier === null ? '–' : brier.toFixed(3) },
  ]
  if (unmapped > 0) items.splice(3, 0, { label: 'Result could not be used', value: unmapped })
  return (
    <Card padding="19px 0 12px">
      <div style={{ padding: '0 19px' }}>
        <SectionTitle
          aside={
            <Button variant="default" loading={isRefreshing} onClick={onRefresh}>
              Refresh
            </Button>
          }
        >
          The numbers
        </SectionTitle>
        <Figures items={items} />
        <p className="t-caption c-tertiary" style={{ marginTop: 4 }}>
          The Brier score measures how far off you were. 0 is perfect, and always saying 50% gives
          0.25.
        </p>
      </div>
      {buckets.length > 0 && (
        <div
          className={ui.tableScroll}
          style={{ marginTop: 16 }}
          role="region"
          aria-label="Your estimates by size"
          tabIndex={0}
        >
          <table className={ui.table} style={{ minWidth: 460 }}>
            <thead>
              <tr>
                <th>Your estimates</th>
                <th data-right>Matches</th>
                <th data-right>You said</th>
                <th data-right>It happened</th>
                <th data-right>Difference</th>
              </tr>
            </thead>
            <tbody>
              {buckets.map(({ bucket, count, mean_estimate: said, actual_win_rate: happened }) => (
                <tr key={bucket}>
                  <td>{bucketName(bucket)}</td>
                  <td data-right>{count}</td>
                  <td data-right>{said === null ? '–' : percent(said)}</td>
                  <td data-right>{happened === null ? '–' : percent(happened)}</td>
                  <td data-right>
                    {said === null || happened === null ? '–' : difference(said, happened)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  )
}

/** "0.7-0.8" becomes "70–80%". */
const bucketName = (bucket: string) =>
  `${bucket
    .split('-')
    .map((end) => Math.round(Number(end) * 100))
    .join('–')}%`

function difference(said: number, happened: number): string {
  const points = Math.round((said - happened) * 100)
  if (points === 0) return 'None'
  return `${Math.abs(points)} too ${points > 0 ? 'high' : 'low'}`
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

const share = (yes: number, no: number) =>
  yes + no === 0 ? 'No answers yet' : `${yes} of ${yes + no}, ${percent(yes / (yes + no))}`

function YourFeedback({ feedback }: { feedback: CalibrationFeedbackSummary }) {
  return (
    <Card padding="19px 19px 11px">
      <h2 className="t-section">Your feedback</h2>
      {feedback.total === 0 ? (
        <p className="t-body c-secondary" style={{ margin: '4px 0 8px' }}>
          Rate a few analyses to see here how useful and how often right they were for you.
        </p>
      ) : (
        <Figures
          items={[
            { label: 'Analyses with feedback', value: feedback.total },
            { label: 'Useful', value: share(feedback.useful_true, feedback.useful_false) },
            {
              label: 'Verdict right',
              value: share(feedback.verdict_right_true, feedback.verdict_right_false),
            },
          ]}
        />
      )}
    </Card>
  )
}

function RatedVerdicts() {
  const [groupBy, setGroupBy] = useState<'league' | 'market'>('market')
  const { data, error, isFetching, refetch } = useReliability(groupBy)
  return (
    <Card padding="19px 19px 8px">
      <SectionTitle
        aside={
          <SegmentedControl
            aria-label="Group by"
            value={groupBy}
            onChange={(value) => setGroupBy(value as typeof groupBy)}
            data={[
              { value: 'market', label: 'By market' },
              { value: 'league', label: 'By league' },
            ]}
          />
        }
      >
        Verdicts you rated
      </SectionTitle>
      <p className="t-small c-secondary" style={{ marginTop: 4 }}>
        How often you called them right in your feedback.
      </p>
      <div className={classes.list} aria-live="polite">
        {!data && error && (
          <QueryError
            title="Your ratings could not be loaded"
            error={error}
            onRetry={() => void refetch()}
            isRetrying={isFetching}
          />
        )}
        <Rows>
          {!data && !error && <p className={`${classes.row} t-body c-secondary`}>Loading</p>}
          {data?.groups.length === 0 && (
            <p className={`${classes.row} t-body c-secondary`}>You have not rated a verdict yet.</p>
          )}
          {data?.groups.map(
            ({ key, verdict_right_true: right, verdict_right_false: wrong, accuracy }) => (
              <div key={key} className={classes.row}>
                <span className="t-body">{groupName(key)}</span>
                <span className="t-small c-secondary">
                  {right} right, {wrong} wrong
                </span>
                <span className={`${classes.accuracy} t-strong`}>
                  {accuracy === null ? '–' : percent(accuracy)}
                </span>
              </div>
            ),
          )}
        </Rows>
      </div>
    </Card>
  )
}

function groupName(key: string): string {
  if (isSelection(key)) return SELECTION_INFO[key].label
  return (MARKET_NAMES as Record<string, string>)[key] ?? key
}
