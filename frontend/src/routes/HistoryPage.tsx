import { Button, Group, SegmentedControl, Select } from '@mantine/core'
import { IconChevronDown, IconHistory } from '@tabler/icons-react'
import { useState } from 'react'
import { Link } from 'react-router'

import type { AnalysisSummary } from '@/api/types'
import { Glyph } from '@/components/icons'
import { CardSkeleton } from '@/components/LoadingStates'
import { QueryError } from '@/components/QueryError'
import { Card, EmptyState, Page } from '@/components/ui'
import ui from '@/components/ui.module.css'
import { VerdictBadge } from '@/components/VerdictBadge'
import { VERDICTS } from '@/utils/verdicts'
import { MAX_ANALYSES, useAnalyses } from '@/hooks/useAnalyses'
import { movedTowardUs, type Outcome, useOutcomes } from '@/hooks/useOutcomes'
import { formatDayTime, formatPrice, lowerDay, matchName, plural } from '@/utils/format'
import { analysisPath, PATHS } from '@/utils/links'
import { SELECTION_INFO } from '@/utils/selection'

import classes from './HistoryPage.module.css'

const PAGE_SIZE = 10
const DAY_MS = 24 * 60 * 60 * 1000
const ANY = 'any'

const PERIODS = [
  { value: '7', label: 'Last 7 days' },
  { value: '30', label: 'Last 30 days' },
  { value: ANY, label: 'Any time' },
]

export default function HistoryPage() {
  const { data, error, isFetching, isPending, refetch } = useAnalyses({ limit: MAX_ANALYSES })
  const [kind, setKind] = useState(ANY)
  const [verdict, setVerdict] = useState(ANY)
  const [league, setLeague] = useState(ANY)
  const [period, setPeriod] = useState('30')
  const [openedAt] = useState(() => Date.now())
  const [count, setCount] = useState(PAGE_SIZE)

  const all = data?.items ?? []
  const leagues = [...new Set(all.map((item) => item.league))].sort()
  const items = all.filter(
    (item) =>
      (kind === ANY || item.depth_mode === kind) &&
      (verdict === ANY || item.verdict === verdict) &&
      (league === ANY || item.league === league) &&
      (period === ANY || openedAt - Date.parse(item.created_at_iso) <= Number(period) * DAY_MS),
  )
  const shown = items.slice(0, count)
  const outcomes = useOutcomes(shown)

  const filter = (
    label: string,
    value: string,
    onChange: (value: string) => void,
    options: { value: string; label: string }[],
  ) => (
    <Select
      aria-label={label}
      w={150}
      rightSection={<Glyph icon={IconChevronDown} size={16} />}
      data={options}
      value={value}
      onChange={(next) => {
        onChange(next ?? ANY)
        setCount(PAGE_SIZE)
      }}
    />
  )

  return (
    <Page
      title="History"
      subtitle="Every analysis you have run, with what the price did afterwards"
    >
      {data && all.length === 0 ? (
        <Card>
          <EmptyState
            icon={<Glyph icon={IconHistory} size={24} />}
            title="Your analyses will appear here"
            text="Pick a match and run a quick analysis. It takes a few seconds."
            action={
              <Button component={Link} to={PATHS.board} variant="default">
                Open match board
              </Button>
            }
          />
        </Card>
      ) : (
        <>
          <Group justify="space-between" gap={12}>
            <Group gap={12}>
              <SegmentedControl
                aria-label="Kind"
                value={kind}
                onChange={(next) => {
                  setKind(next)
                  setCount(PAGE_SIZE)
                }}
                data={[
                  { value: ANY, label: 'All' },
                  { value: 'quick', label: 'Quick' },
                  { value: 'deep', label: 'Deep' },
                ]}
              />
              {filter('Verdict', verdict, setVerdict, [
                { value: ANY, label: 'Any verdict' },
                ...Object.entries(VERDICTS).map(([value, { label }]) => ({ value, label })),
              ])}
              {filter('League', league, setLeague, [
                { value: ANY, label: 'Any league' },
                ...leagues.map((name) => ({ value: name, label: name })),
              ])}
            </Group>
            {filter('Period', period, setPeriod, PERIODS)}
          </Group>
          {isPending && <CardSkeleton />}
          {error && !data && (
            <Card>
              <QueryError
                title="Your history could not be loaded"
                error={error}
                onRetry={() => void refetch()}
                isRetrying={isFetching}
              />
            </Card>
          )}
          {data && (
            <>
              <Summary shown={shown} outcomes={outcomes} total={items.length} />
              <Card padding={0}>
                {shown.length > 0 ? (
                  <HistoryTable items={shown} outcomes={outcomes} />
                ) : (
                  <EmptyState
                    title="No analysis fits these filters"
                    text="Choose another verdict, league or period."
                  />
                )}
                <div className={classes.footer}>
                  <p className="t-small c-secondary">
                    Showing {shown.length} of {items.length}
                    {data.total > all.length && `, from your latest ${all.length} analyses`}
                  </p>
                  {items.length > shown.length && (
                    <button
                      type="button"
                      className={`${classes.more} t-small-strong`}
                      onClick={() => setCount(count + PAGE_SIZE)}
                    >
                      Show more
                    </button>
                  )}
                </div>
              </Card>
            </>
          )}
        </>
      )}
    </Page>
  )
}

type SummaryProps = { shown: AnalysisSummary[]; outcomes: Outcome[]; total: number }

function Summary({ shown, outcomes, total }: SummaryProps) {
  const scored = outcomes.filter((outcome, index) => {
    return shown[index]?.verdict !== 'NO_SIGNAL' && movedTowardUs(outcome) !== null
  })
  const toward = scored.filter((outcome) => movedTowardUs(outcome)).length
  const upcoming = outcomes.filter(
    ({ kickoff, priceAtKickoff }) => kickoff && priceAtKickoff === null,
  ).length
  return (
    <Card padding="19px 19px 20px">
      <h2 className="t-section">
        {scored.length > 0
          ? `The price moved toward our estimate in ${toward} of ${scored.length} finished matches below`
          : 'No finished match to compare yet'}
      </h2>
      <p className="t-small c-secondary" style={{ marginTop: 2 }}>
        {plural(total, 'analysis', 'analyses')}. Of those below, {upcoming} have not kicked off yet.
        Only deep analyses of the match result have an estimate to compare with.
      </p>
    </Card>
  )
}

function whatHappened(item: AnalysisSummary, outcome: Outcome): string {
  const { kickoff, priceThen, priceAtKickoff } = outcome
  if (!kickoff) return ''
  if (Date.parse(kickoff) > Date.now()) return `Kicks off ${lowerDay(formatDayTime(kickoff))}`
  if (item.verdict === 'NO_SIGNAL') return 'Not scored'
  const isToward = movedTowardUs(outcome)
  if (isToward !== null) return isToward ? 'Moved toward us' : 'Moved away'
  if (priceThen === null || priceAtKickoff === null) return 'Not known'
  const change = priceAtKickoff - priceThen
  if (Math.abs(change) < 0.005) return 'Price did not move'
  return change > 0 ? 'Price rose' : 'Price fell'
}

function HistoryTable({ items, outcomes }: { items: AnalysisSummary[]; outcomes: Outcome[] }) {
  return (
    <div className={ui.tableScroll}>
      <table className={`${ui.table} ${classes.table}`}>
        <thead>
          <tr>
            <th>When</th>
            <th>Match</th>
            <th>Market</th>
            <th>Kind</th>
            <th>Verdict</th>
            <th data-right>Price then</th>
            <th data-right>Estimate</th>
            <th data-right>At kick-off</th>
            <th>What happened</th>
          </tr>
        </thead>
        <tbody>
          {items.map((item, index) => {
            const outcome = outcomes[index]
            return (
              <tr key={item.id} data-link>
                <td className="c-secondary">{formatDayTime(item.created_at_iso)}</td>
                <td>
                  <Link to={analysisPath(item)} className={`${ui.cover} t-strong`}>
                    {matchName(item.match_label)}
                  </Link>
                  <p className="t-caption c-tertiary">{item.league}</p>
                </td>
                <td>{SELECTION_INFO[item.selection].short}</td>
                <td className="c-secondary">{item.depth_mode === 'quick' ? 'Quick' : 'Deep'}</td>
                <td>
                  <VerdictBadge verdict={item.verdict} />
                </td>
                <td className="t-small-strong" data-right>
                  {formatPrice(outcome?.priceThen)}
                </td>
                <td className="c-secondary" data-right>
                  {formatPrice(outcome?.estimate)}
                </td>
                <td data-right>{formatPrice(outcome?.priceAtKickoff)}</td>
                <td className="c-secondary">{outcome && whatHappened(item, outcome)}</td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}
