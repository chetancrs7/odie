import { Button, Group, SegmentedControl } from '@mantine/core'
import { useState } from 'react'
import { Link } from 'react-router'

import type { MarketGroup, Selection } from '@/api/types'
import { MarketControl, OutcomeControl } from '@/components/MatchControls'
import { PageSkeleton } from '@/components/LoadingStates'
import { PriceChart } from '@/components/PriceChart'
import { QueryError } from '@/components/QueryError'
import { Card, Column, Columns, EmptyState, Page, SectionTitle } from '@/components/ui'
import ui from '@/components/ui.module.css'
import { useKnownReport } from '@/hooks/useKnownAnalyses'
import { useMatchOdds } from '@/hooks/useMatchOdds'
import { useNow } from '@/hooks/useNow'
import { useSelectedMatch } from '@/hooks/useSelectedMatch'
import { formatDayTime, formatPrice, formatPriceChange, lowerDay, plural } from '@/utils/format'
import { PATHS, withMatch } from '@/utils/links'
import {
  averagePrice,
  largestRounds,
  movementText,
  newsBefore,
  openedAt,
  openingPrice,
  priceChanges,
  type PriceRound,
  type PriceSeries,
} from '@/utils/prices'
import { type DatedNews, datedNews } from '@/utils/report'
import { MARKET_GROUPS, SELECTION_INFO, selectionsOf } from '@/utils/selection'

import classes from './OddsPage.module.css'

const DAY_MS = 24 * 60 * 60 * 1000
const CHANGES_SHOWN = 8
const LETTERS = ['A', 'B', 'C']

const day = (at: number) => formatDayTime(new Date(at).toISOString())

function movementTitle(selection: Selection, series: PriceSeries[]): string {
  const { label } = SELECTION_INFO[selection]
  const [from, to] = [openingPrice(series), averagePrice(series)]
  if (from === null || to === null) return label
  if (Math.abs(to - from) < 0.005) return `${label} has stayed at ${formatPrice(to)}`
  const verb = to < from ? 'fell' : 'rose'
  return `${label} ${verb} from ${formatPrice(from)} to ${formatPrice(to)}`
}

export default function OddsPage() {
  const { match, selection, setSelection, isPending, error, refetch } = useSelectedMatch()
  const odds = useMatchOdds(match?.id)
  const { report, deep, chance } = useKnownReport(match?.id, selection)
  const [range, setRange] = useState('all')
  const now = useNow()

  const subtitle =
    match &&
    `${match.home_team} v ${match.away_team}, ${match.league}, ${lowerDay(formatDayTime(match.kickoff_iso))}`

  if (!match) {
    return (
      <Page title="Odds history">
        {isPending && <PageSkeleton />}
        {error && (
          <Card>
            <QueryError title="The match could not be loaded" error={error} onRetry={refetch} />
          </Card>
        )}
        {!isPending && !error && (
          <Card>
            <EmptyState title="No upcoming matches" text="There are no prices to show yet." />
          </Card>
        )}
      </Page>
    )
  }

  const until = Math.min(now, Date.parse(match.kickoff_iso))
  const since = range === 'day' ? until - DAY_MS : undefined
  const series = odds.prices[selection]
  const news = datedNews((deep ?? report)?.report.citations)
  const allChanges = priceChanges(series)
  const changes = allChanges.filter(({ at }) => !since || at >= since)
  const rounds = largestRounds(changes, news)
  const start = since ?? openedAt(series)

  return (
    <Page
      title="Odds history"
      subtitle={subtitle}
      about={`${match.home_team} v ${match.away_team}`}
    >
      <Group justify="space-between" gap={12}>
        <MarketControl value={selection} onChange={setSelection} />
        <Group gap={12}>
          <OutcomeControl value={selection} onChange={setSelection} />
          <SegmentedControl
            aria-label="Period"
            value={range}
            onChange={setRange}
            data={[
              { value: 'all', label: 'Since opening' },
              { value: 'day', label: 'Last 24 h' },
            ]}
          />
        </Group>
      </Group>

      <Card padding={19}>
        {odds.isError && (
          <QueryError
            title="The prices could not be loaded"
            error={odds.error}
            onRetry={() => void odds.refetch()}
            isRetrying={odds.isFetching}
          />
        )}
        {odds.isSuccess && series.length === 0 && (
          <EmptyState title="No prices yet" text="No bookmaker has a price for this outcome." />
        )}
        {series.length > 0 && start !== null && (
          <>
            <h2 className="t-figure">{movementTitle(selection, series)}</h2>
            <p className="t-small c-secondary" style={{ marginTop: 2 }}>
              {SELECTION_INFO[selection].label} price at each bookmaker, {lowerDay(day(start))} to
              now
            </p>
            <div className={classes.movement}>
              <PriceChart
                title={`${SELECTION_INFO[selection].label}: price at each bookmaker`}
                series={series}
                height={316}
                estimate={chance && 1 / chance}
                since={since}
                until={until}
                events={rounds.map(({ at }, index) => ({
                  at,
                  label: day(at),
                  letter: LETTERS[index],
                }))}
              />
              <div>
                {rounds.length === 0 && (
                  <p className="t-body c-secondary">The price has not changed in this time.</p>
                )}
                <ol className={classes.rounds}>
                  {rounds.map((round, index) => (
                    <RoundItem
                      key={round.at}
                      round={round}
                      letter={LETTERS[index] ?? ''}
                      isChecked={report !== undefined}
                    />
                  ))}
                </ol>
                {!report && rounds.length > 0 && (
                  <Button
                    component={Link}
                    to={withMatch(PATHS.deep, match.id, { selection })}
                    variant="default"
                    mt={12}
                  >
                    Look for the causes
                  </Button>
                )}
              </div>
            </div>
          </>
        )}
      </Card>

      <Columns side={404}>
        <Changes
          key={`${selection}${range}`}
          changes={changes}
          news={news}
          isChecked={report !== undefined}
          label={SELECTION_INFO[selection].label}
        />
        <Column>
          {MARKET_GROUPS.filter((group) => group !== SELECTION_INFO[selection].group).map(
            (group) => (
              <OtherMarket key={group} group={group} prices={odds.prices} until={until} />
            ),
          )}
        </Column>
      </Columns>
    </Page>
  )
}

type RoundItemProps = { round: PriceRound; letter: string; isChecked: boolean }

function RoundItem({ round, letter, isChecked }: RoundItemProps) {
  const first = round.changes[0]
  if (!first) return null
  const others = new Set(round.changes.map(({ bookmaker }) => bookmaker)).size - 1
  const verb = first.to < first.from ? 'cuts' : 'raises'
  const { news } = round
  return (
    <li>
      <span className={`${classes.letter} t-caption-strong`}>{letter}</span>
      <div>
        <p className="t-strong">{day(round.at)}</p>
        <p className="t-small c-secondary">
          {news && `${news.title}. `}
          {first.bookmaker} {verb} its price to {formatPrice(first.to)}
          {others > 0 && `, and ${plural(others, 'other')} also moved`}.
        </p>
        <p className="t-caption-strong c-secondary" style={{ marginTop: 4 }}>
          {news ? (
            <>
              Source:{' '}
              {news.url ? (
                <a href={news.url} target="_blank" rel="noreferrer">
                  {news.source || 'news article'}
                </a>
              ) : (
                news.source || 'news article'
              )}
            </>
          ) : isChecked ? (
            'No source found'
          ) : (
            'News not checked yet'
          )}
        </p>
      </div>
    </li>
  )
}

type ChangesProps = {
  changes: ReturnType<typeof priceChanges>
  news: DatedNews[]
  isChecked: boolean
  label: string
}

function Changes({ changes, news, isChecked, label }: ChangesProps) {
  const [showsAll, setShowsAll] = useState(false)
  const shown = showsAll ? changes : changes.slice(0, CHANGES_SHOWN)
  const hidden = changes.length - shown.length

  const cause = (change: (typeof changes)[number]) =>
    newsBefore(change.at, news)?.title ??
    (change.followed ? `Followed ${change.followed}` : isChecked ? 'No news found' : 'Not checked')

  return (
    <Card padding={0}>
      <div style={{ padding: '15px 19px' }}>
        <SectionTitle aside={`${label}, latest first`}>Price changes</SectionTitle>
      </div>
      <div className={ui.tableScroll}>
        <table className={`${ui.table} ${classes.changes}`}>
          <thead>
            <tr>
              <th>Time</th>
              <th>Bookmaker</th>
              <th data-right>From</th>
              <th data-right>To</th>
              <th data-right>Change</th>
              <th className={classes.cause}>Likely cause</th>
            </tr>
          </thead>
          <tbody>
            {shown.map((change) => (
              <tr key={`${change.at}${change.bookmaker}`} className={classes.change}>
                <td className="c-secondary">{day(change.at)}</td>
                <td className="t-small-medium">{change.bookmaker}</td>
                <td className="c-secondary" data-right>
                  {formatPrice(change.from)}
                </td>
                <td className="t-small-strong" data-right>
                  {formatPrice(change.to)}
                </td>
                <td className="c-secondary" data-right>
                  {formatPriceChange(change.from, change.to)}
                </td>
                <td className={classes.cause}>{cause(change)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {changes.length === 0 && (
        <p className="t-small c-secondary" style={{ padding: '12px 19px' }}>
          No bookmaker has changed this price.
        </p>
      )}
      {hidden > 0 && (
        <button type="button" className={classes.more} onClick={() => setShowsAll(true)}>
          Show {plural(hidden, 'earlier change')}
        </button>
      )}
    </Card>
  )
}

type OtherMarketProps = {
  group: MarketGroup
  prices: ReturnType<typeof useMatchOdds>['prices']
  until: number
}

function OtherMarket({ group, prices, until }: OtherMarketProps) {
  const selection = selectionsOf(group)[0]
  if (!selection) return null
  const { label } = SELECTION_INFO[selection]
  const series = prices[selection]
  return (
    <Card padding="13px 15px 9px">
      <h2 className="t-section">{label}</h2>
      <p className="t-small c-secondary" style={{ margin: '2px 0 12px' }}>
        {movementText(series)}
      </p>
      {series.length > 0 && (
        <PriceChart
          title={`${label}: price at each bookmaker`}
          series={series}
          height={136}
          until={until}
          isSmall
        />
      )}
    </Card>
  )
}
