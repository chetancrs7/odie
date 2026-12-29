import { Button, Skeleton } from '@mantine/core'
import { IconBolt, IconStack2 } from '@tabler/icons-react'
import { Link, useNavigate } from 'react-router'

import type { MarketGroup, Selection } from '@/api/types'
import { EstimateFigures } from '@/components/EstimateFigures'
import { Glyph } from '@/components/icons'
import { Pipeline } from '@/components/Pipeline'
import { PitchLines } from '@/components/Pitch'
import { PriceChart, Sparkline } from '@/components/PriceChart'
import { QueryError } from '@/components/QueryError'
import { SectionTitle } from '@/components/ui'
import { VerdictBadge } from '@/components/VerdictBadge'
import { WatchButton } from '@/components/WatchButton'
import { useDeepRun } from '@/hooks/useDeepRun'
import { useKnownReport } from '@/hooks/useKnownAnalyses'
import { useMatchDetail } from '@/hooks/useMatchDetail'
import { type MatchPrices, useMatchOdds } from '@/hooks/useMatchOdds'
import { useNow } from '@/hooks/useNow'
import {
  formatDayTime,
  formatPrice,
  formatTime,
  lowerDay,
  plural,
  untilKickoff,
} from '@/utils/format'
import { PATHS, withMatch } from '@/utils/links'
import {
  averagePrice,
  averageSeries,
  largestRounds,
  openedAt,
  openingPrice,
  priceChanges,
} from '@/utils/prices'
import { agentSteps, datedNews, headline, traceFromReport, missingEstimate } from '@/utils/report'
import {
  MARKET_GROUPS,
  MARKET_NAMES,
  marketAndOutcome,
  SELECTION_INFO,
  selectionsOf,
} from '@/utils/selection'

import classes from './BoardPage.module.css'

type Props = { matchId: string; selection: Selection }

/** The right side of the board: everything about one match at a glance */
export function SelectedMatch({ matchId, selection }: Props) {
  const { data: match, error, refetch, isFetching } = useMatchDetail(matchId)
  const { prices } = useMatchOdds(matchId)
  const now = useNow()
  const navigate = useNavigate()

  if (error && !match) {
    return (
      <QueryError
        title="The match could not be loaded"
        error={error}
        onRetry={() => void refetch()}
        isRetrying={isFetching}
      />
    )
  }
  if (!match) return <Skeleton height={600} radius={0} />

  const kickoff = match.kickoff_iso
  return (
    <>
      <div className={classes.match}>
        <PitchLines part="center" />
        <div>
          <h2 className="t-page">
            {match.home_team} v {match.away_team}
          </h2>
          <p className="t-small c-secondary" style={{ marginTop: 4 }}>
            {match.league}, {lowerDay(formatDayTime(kickoff))}, {untilKickoff(kickoff, now)}
          </p>
        </div>
        <WatchButton matchId={matchId} selection={selection} />
      </div>
      <QuickSection matchId={matchId} selection={selection} prices={prices} />
      <OddsSection
        matchId={matchId}
        selection={selection}
        prices={prices}
        until={Math.min(now, Date.parse(kickoff))}
        onSelect={(next) =>
          void navigate(withMatch(PATHS.board, matchId, { selection: next }), {
            replace: true,
            preventScrollReset: true,
          })
        }
      />
      <DeepSection matchId={matchId} selection={selection} />
    </>
  )
}

function QuickSection({ matchId, selection, prices }: Props & { prices: MatchPrices }) {
  const { latest, report, chance, isPending } = useKnownReport(matchId, selection)
  const text = report && headline(report.report, report.verdict)
  return (
    <section className={classes.section}>
      <SectionTitle aside={marketAndOutcome(selection)}>Quick analysis</SectionTitle>
      <div className={classes.quick}>
        <div className={classes.verdict}>
          {isPending && <Skeleton height={100} />}
          {latest && !isPending && (
            <>
              <VerdictBadge verdict={latest.verdict} />
              {text && <h3 className="t-figure">{text.title}</h3>}
              {text?.text && <p className="t-body c-secondary">{text.text}</p>}
              {report?.is_placeholder && (
                <p className="t-caption c-tertiary">This is sample data, not a real analysis.</p>
              )}
            </>
          )}
          {!latest && !isPending && (
            <>
              <h3 className="t-figure">Not checked yet</h3>
              <p className="t-body c-secondary">
                Nobody has analyzed this price yet. A quick analysis takes a few seconds.
              </p>
              <Button
                component={Link}
                to={withMatch(PATHS.quick, matchId, { selection })}
                variant="default"
                leftSection={<Glyph icon={IconBolt} size={16} />}
              >
                Quick analysis
              </Button>
            </>
          )}
        </div>
        <div>
          <EstimateFigures series={prices[selection]} chance={chance} dense />
          <p className="t-caption c-tertiary">{missingEstimate(selection, chance)}</p>
        </div>
      </div>
    </section>
  )
}

type OddsSectionProps = Props & {
  prices: MatchPrices
  until: number
  onSelect: (selection: Selection) => void
}

function OddsSection({ matchId, selection, prices, until, onSelect }: OddsSectionProps) {
  const { report, deep, chance } = useKnownReport(matchId, selection)
  const series = prices[selection]
  const news = datedNews((deep ?? report)?.report.citations)
  // Only mark the news that came right before the largest price change.
  const cause = largestRounds(priceChanges(series), news, 1)[0]?.news
  const opened = openedAt(series)
  const { group } = SELECTION_INFO[selection]

  return (
    <section className={classes.section}>
      <SectionTitle
        aside={
          opened !== null &&
          `Average of ${plural(series.length, 'bookmaker')} since ${lowerDay(formatDayTime(new Date(opened).toISOString()))}`
        }
      >
        Odds movement
      </SectionTitle>
      <div className={classes.tabs}>
        {MARKET_GROUPS.map((one) => (
          <MarketTab
            key={one}
            group={one}
            selection={one === group ? selection : (selectionsOf(one)[0] ?? selection)}
            prices={prices}
            isCurrent={one === group}
            onSelect={onSelect}
          />
        ))}
      </div>
      {series.length > 0 ? (
        <PriceChart
          title={`${SELECTION_INFO[selection].label}: price at each bookmaker`}
          series={series}
          height={232}
          estimate={chance && 1 / chance}
          until={until}
          events={
            cause
              ? [
                  {
                    at: cause.at,
                    label: `${cause.title.slice(0, 34)}${cause.title.length > 34 ? '…' : ''}, ${formatTime(new Date(cause.at).toISOString())}`,
                  },
                ]
              : []
          }
        />
      ) : (
        <p className="t-body c-secondary">There are no prices for this market yet.</p>
      )}
    </section>
  )
}

type MarketTabProps = {
  group: MarketGroup
  selection: Selection
  prices: MatchPrices
  isCurrent: boolean
  onSelect: (selection: Selection) => void
}

function MarketTab({ group, selection, prices, isCurrent, onSelect }: MarketTabProps) {
  const series = prices[selection]
  return (
    <button
      type="button"
      className={classes.tab}
      aria-pressed={isCurrent}
      onClick={() => onSelect(selection)}
    >
      <span className="t-small-strong truncate">{MARKET_NAMES[group]}</span>
      <span className="t-caption c-secondary">{SELECTION_INFO[selection].outcome}</span>
      <span style={{ marginTop: 4 }}>
        <span className="t-figure">{formatPrice(averagePrice(series))}</span>{' '}
        <span className="t-small c-secondary">from {formatPrice(openingPrice(series))}</span>
      </span>
      <Sparkline points={averageSeries(series)} />
    </button>
  )
}

function DeepSection({ matchId, selection }: Props) {
  const run = useDeepRun()
  const { deep } = useKnownReport(matchId, selection)
  const isThisRun = run.request?.match_id === matchId && run.request.selection === selection
  const isRunning = isThisRun && run.isStreaming
  const trace = isRunning ? run.trace : deep ? traceFromReport(deep.report) : []
  const steps = agentSteps(trace, isRunning || !deep ? 'running' : 'finished')
  const current = steps.findIndex(({ state }) => state === 'running') + 1

  let status = 'Not run yet'
  if (isRunning && run.startedAt) {
    const startedAt = formatTime(new Date(run.startedAt).toISOString())
    status = current ? `Step ${current} of 5, started ${startedAt}` : `Started ${startedAt}`
  } else if (deep) {
    status = `Finished ${lowerDay(formatDayTime(deep.created_at_iso))}`
  }

  return (
    <section className={classes.section}>
      <SectionTitle aside={status}>Deep analysis</SectionTitle>
      <div style={{ marginTop: 14 }}>
        <Pipeline steps={steps} />
      </div>
      <div className={classes.actions}>
        <Button
          component={Link}
          to={withMatch(PATHS.deep, matchId, {
            selection,
            analysis: isRunning ? null : deep?.id,
            share: isRunning ? null : deep?.share_token,
          })}
          variant="default"
          leftSection={<Glyph icon={IconStack2} size={16} />}
        >
          {isRunning ? 'Follow the analysis' : deep ? 'Read the report' : 'Run deep analysis'}
        </Button>
      </div>
    </section>
  )
}
