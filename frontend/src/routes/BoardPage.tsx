import { Button, Skeleton } from '@mantine/core'
import { IconArrowRight, IconCloudOff, IconLayoutList, IconRefresh } from '@tabler/icons-react'
import dayjs from 'dayjs'
import { useState } from 'react'
import { Link, useSearchParams } from 'react-router'

import type { BoardItem, MatchListItem, Selection, Verdict } from '@/api/types'
import { Glyph } from '@/components/icons'
import { QueryError } from '@/components/QueryError'
import { EmptyState, Page } from '@/components/ui'
import { VerdictBadge } from '@/components/VerdictBadge'
import { WatchStar } from '@/components/WatchStar'
import { VERDICTS } from '@/utils/verdicts'
import { useBoard } from '@/hooks/useBoard'
import { useUpcomingMatches } from '@/hooks/useMatchesList'
import { formatDay, formatPrice, formatTime } from '@/utils/format'
import { PATHS, withMatch } from '@/utils/links'
import { isSelection, SELECTION_INFO, SELECTIONS } from '@/utils/selection'

import classes from './BoardPage.module.css'
import { SelectedMatch } from './SelectedMatch'

type Filter = Verdict | 'ALL'

const FILTERS: { value: Filter; label: string }[] = [
  { value: 'ALL', label: 'All' },
  ...(['VALUE', 'TRAP_PASS', 'WAIT', 'NO_SIGNAL'] as const).map((verdict) => ({
    value: verdict,
    label: VERDICTS[verdict].label,
  })),
]

const KEY: [Verdict, string][] = [
  ['VALUE', 'Price looks better than our estimate'],
  ['WAIT', 'Movement has not settled yet'],
  ['TRAP_PASS', 'Price looks worse than it should'],
  ['NO_SIGNAL', 'Nothing meaningful to explain'],
]

type Row = { item: BoardItem; prices: MatchListItem | undefined; selection: Selection }

/** The analyzed selection, or else the one whose price has moved most */
function mainSelection(item: BoardItem, prices: MatchListItem | undefined): Selection {
  if (item.latest_analysis) return item.latest_analysis.selection
  const moved = (selection: Selection) =>
    Math.abs(prices?.odds_summary[selection]?.movement_pct ?? 0)
  return SELECTIONS.reduce((best, next) => (moved(next) > moved(best) ? next : best))
}

export default function BoardPage() {
  const board = useBoard()
  const matches = useUpcomingMatches()
  const [params] = useSearchParams()
  const [filter, setFilter] = useState<Filter>('ALL')

  const rows: Row[] = (board.data?.items ?? []).map((item) => {
    const prices = matches.data?.items.find(({ id }) => id === item.match.id)
    return { item, prices, selection: mainSelection(item, prices) }
  })
  const verdictOf = ({ item }: Row) => item.latest_analysis?.verdict
  const shown = rows.filter((row) => filter === 'ALL' || verdictOf(row) === filter)
  const count = (value: Filter) =>
    value === 'ALL' ? rows.length : rows.filter((row) => verdictOf(row) === value).length

  const asked = params.get('match')
  const askedSelection = params.get('selection')
  const current = rows.find(({ item }) => item.match.id === asked)
  // The search also finds matches that are too far away for the board.
  const matchId = asked ?? rows[0]?.item.match.id
  const selection = isSelection(askedSelection)
    ? askedSelection
    : ((current ?? rows[0])?.selection ?? '1x2_home')

  const isDelayed = board.isError && board.data !== undefined
  const updatedAt = board.data ? dayjs(board.dataUpdatedAt).format('HH:mm') : null
  const retry = () => void Promise.all([board.refetch(), matches.refetch()])
  const label = FILTERS.find(({ value }) => value === filter)?.label

  return (
    <Page
      title="Match board"
      subtitle={`${dayjs().format('dddd D MMMM')}${updatedAt ? `, prices checked ${updatedAt}` : ''}`}
    >
      <div className={classes.layout}>
        <section className={classes.panel} aria-label="Upcoming matches">
          {isDelayed ? (
            <div className={classes.delayed} role="alert">
              <Glyph icon={IconCloudOff} />
              <div>
                <h2 className="t-strong">These prices are from {updatedAt}</h2>
                <p className="t-small">
                  Verdicts are on hold until the connection is back. We try again every minute.
                </p>
              </div>
              <Button
                variant="default"
                leftSection={<Glyph icon={IconRefresh} size={16} />}
                loading={board.isFetching}
                onClick={retry}
              >
                Try now
              </Button>
            </div>
          ) : (
            <div className={classes.header}>
              <h2 className="t-section">Upcoming matches</h2>
              <div className={classes.filters}>
                {board.data
                  ? FILTERS.map(({ value, label: name }) => (
                      <button
                        key={value}
                        type="button"
                        className={`${classes.filter} t-small-medium`}
                        aria-pressed={filter === value}
                        onClick={() => setFilter(value)}
                      >
                        {name}
                        <span>{count(value)}</span>
                      </button>
                    ))
                  : [52, 72, 96, 64].map((width) => (
                      <Skeleton key={width} width={width} height={26} />
                    ))}
              </div>
            </div>
          )}

          {board.isPending && <LoadingRows />}
          {board.isError && !board.data && (
            <QueryError
              title="The matches could not be loaded"
              error={board.error}
              onRetry={retry}
              isRetrying={board.isFetching}
            />
          )}
          {board.data && rows.length === 0 && (
            <EmptyState
              icon={<Glyph icon={IconLayoutList} size={24} />}
              title="No upcoming matches"
              text="No match with prices kicks off in the next seven days."
            />
          )}
          {rows.length > 0 && shown.length === 0 && (
            <EmptyState
              icon={<Glyph icon={IconLayoutList} size={24} />}
              title={`No match is rated ${label} right now`}
              text="That is normal. Verdicts change as prices move and news arrives."
              action={
                <Button variant="default" onClick={() => setFilter('ALL')}>
                  Show all matches
                </Button>
              }
            />
          )}
          <MatchRows rows={shown} currentId={matchId} isDelayed={isDelayed} />

          <div className={classes.key}>
            {KEY.map(([verdict, text]) => (
              <div key={verdict}>
                <VerdictBadge verdict={verdict} />
                <p className="t-caption c-secondary">{text}</p>
              </div>
            ))}
          </div>
        </section>

        <section className={classes.panel} aria-label="Selected match">
          {matchId ? (
            <SelectedMatch key={matchId} matchId={matchId} selection={selection} />
          ) : (
            board.isPending && <Skeleton height={600} radius={0} />
          )}
        </section>
      </div>
    </Page>
  )
}

type MatchRowsProps = { rows: Row[]; currentId: string | undefined; isDelayed: boolean }

function MatchRows({ rows, currentId, isDelayed }: MatchRowsProps) {
  return rows.map((row, index) => {
    const { kickoff_iso } = row.item.match
    const day = formatDay(kickoff_iso)
    const before = rows[index - 1]?.item.match.kickoff_iso
    const isNewDay = before === undefined || formatDay(before) !== day
    const isRelative = ['Today', 'Tomorrow', 'Yesterday'].includes(day)
    return (
      <div key={row.item.match.id}>
        {isNewDay && (
          <h3 className={`${classes.day} t-caption`}>
            <span className="t-caption-strong">
              {isRelative ? day : dayjs(kickoff_iso).format('dddd')}
            </span>
            <span className="c-secondary">{dayjs(kickoff_iso).format('D MMMM')}</span>
          </h3>
        )}
        <MatchRow row={row} isCurrent={row.item.match.id === currentId} isDelayed={isDelayed} />
      </div>
    )
  })
}

type MatchRowProps = { row: Row; isCurrent: boolean; isDelayed: boolean }

function MatchRow({ row, isCurrent, isDelayed }: MatchRowProps) {
  const { item, prices, selection } = row
  const { match, latest_analysis: analysis } = item
  const summary = prices?.odds_summary[selection]
  return (
    <div className={classes.item}>
      <Link
        to={withMatch(PATHS.board, match.id)}
        className={classes.row}
        aria-current={isCurrent || undefined}
        preventScrollReset
      >
        <div>
          <p className="t-small-medium">{formatTime(match.kickoff_iso)}</p>
          <p className={`${classes.league} t-caption c-tertiary truncate`}>{match.league}</p>
        </div>
        <div>
          <p className="t-strong truncate">{match.home_team}</p>
          <p className="t-strong truncate">{match.away_team}</p>
        </div>
        <div className={classes.market}>
          <p className="t-caption c-tertiary">{SELECTION_INFO[selection].short}</p>
          <p className={`${classes.move} t-small`} title="Opening price and best price now">
            <span className="c-secondary">{formatPrice(summary?.opening_price)}</span>
            <Glyph icon={IconArrowRight} size={14} />
            <span className="t-small-strong">{formatPrice(summary?.best_price)}</span>
          </p>
        </div>
        <div>
          {isDelayed ? (
            <span className="t-caption-strong c-secondary">On hold</span>
          ) : analysis ? (
            <VerdictBadge verdict={analysis.verdict} />
          ) : (
            <span className="t-caption c-tertiary">Not checked yet</span>
          )}
        </div>
      </Link>
      <div className={classes.star}>
        <WatchStar
          matchId={match.id}
          selection={selection}
          name={`${match.home_team} v ${match.away_team}`}
        />
      </div>
    </div>
  )
}

function LoadingRows() {
  return (
    <div role="status" aria-label="Loading matches">
      {[130, 112, 142, 120, 136].map((width) => (
        <div key={width} className={classes.row}>
          <div>
            <Skeleton width={40} height={12} />
            <Skeleton width={60} height={10} mt={8} />
          </div>
          <div>
            <Skeleton width={width} height={12} />
            <Skeleton width={width - 20} height={12} mt={8} />
          </div>
          <span className={classes.market} />
          <Skeleton width={80} height={24} />
        </div>
      ))}
    </div>
  )
}
