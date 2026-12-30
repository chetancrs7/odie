import { Button, Group, Loader } from '@mantine/core'
import { IconBolt, IconRefresh, IconStack2 } from '@tabler/icons-react'
import { useQueryClient } from '@tanstack/react-query'
import { useEffect, useEffectEvent } from 'react'
import { Link } from 'react-router'

import type { AnalysisOut, MatchListItem, Selection } from '@/api/types'
import { EstimateFigures } from '@/components/EstimateFigures'
import { Glyph } from '@/components/icons'
import { LimitReached } from '@/components/LimitReached'
import { PageSkeleton } from '@/components/LoadingStates'
import { MarketControl, MatchPicker, OutcomeControl } from '@/components/MatchControls'
import { PriceStrip } from '@/components/PriceStrip'
import { QueryError } from '@/components/QueryError'
import { Card, Column, Columns, EmptyState, Page, Rows, SectionTitle } from '@/components/ui'
import ui from '@/components/ui.module.css'
import { VerdictBadge } from '@/components/VerdictBadge'
import { WatchButton } from '@/components/WatchButton'
import { useAnalyzeStream } from '@/hooks/useAnalyzeStream'
import { useKnownAnalyses, useKnownReport } from '@/hooks/useKnownAnalyses'
import { type MatchPrices, useMatchOdds } from '@/hooks/useMatchOdds'
import { useNow } from '@/hooks/useNow'
import { useReport } from '@/hooks/useReport'
import { useSelectedMatch } from '@/hooks/useSelectedMatch'
import { formatDayTime, formatPrice, formatSeconds, plural } from '@/utils/format'
import { PATHS, withMatch } from '@/utils/links'
import { averagePrice, movementText, openingPrice, type PriceSeries, spread } from '@/utils/prices'
import { headline, missingEstimate } from '@/utils/report'
import { MARKET_NAMES, SELECTION_INFO, SELECTIONS } from '@/utils/selection'

import classes from './QuickPage.module.css'

const HOUR_MS = 60 * 60 * 1000
// Prices that are at most this far apart count as the same.
const SAME_PRICE = 0.05

export default function QuickPage() {
  const page = useSelectedMatch()
  const { match, selection, params, setMatch, setSelection, showAnalysis } = page
  const { prices } = useMatchOdds(match?.id)
  const known = useKnownReport(match?.id, selection)
  // An analysis from the history, or else the latest one
  const asked = params.get('analysis')
  const opened = useReport(asked)
  const isOpenedOne = opened.data?.match_id === match?.id && opened.data?.selection === selection
  const report = asked && isOpenedOne ? opened.data : known.report

  const stream = useAnalyzeStream()
  const { final, cancel, reset } = stream
  const queryClient = useQueryClient()
  const onFinal = useEffectEvent((analysisId: string) => {
    void queryClient.invalidateQueries({ queryKey: ['analyses'] })
    showAnalysis(analysisId)
  })
  useEffect(() => {
    if (final) onFinal(final.analysis_id)
  }, [final])
  // Leaving the page or changing the selection stops the analysis.
  useEffect(() => reset, [match?.id, selection, reset])

  const run = () => match && stream.start({ match_id: match.id, selection, depth_mode: 'quick' })
  const isLoading = known.isPending || (asked !== null && opened.isPending)

  return (
    <Page
      title="Quick analysis"
      subtitle="A short verdict on one market, usually in seconds"
      about={match && `${match.home_team} v ${match.away_team}`}
    >
      <Group justify="space-between" gap={12}>
        <MatchPicker match={match} onChange={setMatch} />
        <Group gap={12}>
          <MarketControl value={selection} onChange={setSelection} />
          <OutcomeControl value={selection} onChange={setSelection} />
        </Group>
      </Group>
      {!match && page.isPending && <PageSkeleton />}
      {!match && page.error && (
        <Card>
          <QueryError
            title="The match could not be loaded"
            error={page.error}
            onRetry={page.refetch}
          />
        </Card>
      )}
      {!match && !page.isPending && !page.error && (
        <Card>
          <EmptyState title="No upcoming matches" text="There is nothing to analyze yet." />
        </Card>
      )}
      {match && (
        <>
          <Columns side={392}>
            <section className={classes.verdict} aria-live="polite" aria-label="Verdict">
              {stream.isStreaming ? (
                <EmptyState
                  icon={<Loader size={24} color="var(--odie-text-primary)" />}
                  title="Checking the price"
                  text="This usually takes a few seconds."
                  action={
                    <Button variant="default" onClick={cancel}>
                      Stop
                    </Button>
                  }
                />
              ) : stream.errorCode === 'rate_limited' ? (
                <LimitReached depth="quick" message={stream.error ?? ''} />
              ) : stream.error ? (
                <EmptyState
                  title="The analysis did not finish"
                  text={stream.error}
                  action={<Button onClick={run}>Try again</Button>}
                />
              ) : isLoading ? (
                <PageSkeleton />
              ) : report ? (
                <Verdict
                  report={report}
                  series={prices[selection]}
                  chance={known.chance}
                  onRunAgain={run}
                />
              ) : (
                <EmptyState
                  icon={<Glyph icon={IconBolt} size={24} />}
                  title="Not checked yet"
                  text="Odie looks at how the price has moved and gives a short verdict."
                  action={
                    <Button leftSection={<Glyph icon={IconBolt} size={16} />} onClick={run}>
                      Run quick analysis
                    </Button>
                  }
                />
              )}
            </section>
            <SideColumn
              match={match}
              selection={selection}
              series={prices[selection]}
              chance={known.chance}
            />
          </Columns>
          <AllMarkets
            matchId={match.id}
            prices={prices}
            selection={selection}
            onSelect={setSelection}
          />
        </>
      )}
    </Page>
  )
}

type VerdictProps = {
  report: AnalysisOut
  series: PriceSeries[]
  chance: number | null
  onRunAgain: () => void
}

function Verdict({ report, series, chance, onRunAgain }: VerdictProps) {
  const { title, text } = headline(report.report, report.verdict)
  const took = formatSeconds(report.latency_ms)
  const label = SELECTION_INFO[report.selection].label
  const average = averagePrice(series)
  const estimate = chance && 1 / chance
  const apart = spread(series)
  const isFar = estimate !== null && average !== null && Math.abs(average - estimate) > SAME_PRICE
  const sources = report.report.citations?.length ?? 0

  const checks = [
    {
      question: 'Is the price far from our estimate?',
      answer:
        estimate === null
          ? 'No estimate for this yet.'
          : `${isFar ? 'Yes' : 'No'}. ${formatPrice(average)} against ${formatPrice(estimate)}.`,
    },
    {
      question: 'Does dated news explain the move?',
      answer:
        report.depth_mode === 'quick'
          ? 'Not checked. Deep analysis does.'
          : sources > 0
            ? `See the ${plural(sources, 'source')} in the report.`
            : 'No. We found no matching news.',
    },
    {
      question: 'Do the bookmakers agree?',
      answer: series.length
        ? `${apart > SAME_PRICE ? 'No' : 'Yes'}. They are ${formatPrice(apart)} apart.`
        : 'There are no prices yet.',
    },
  ]

  return (
    <>
      <div>
        <div className={ui.titleRow}>
          <VerdictBadge verdict={report.verdict} />
          <p className="t-small c-secondary">
            Checked {formatDayTime(report.created_at_iso).replace(/^Today /, 'at ')}
            {took && `, took ${took}`}
          </p>
        </div>
        <h2 className="t-page" style={{ marginTop: 12 }}>
          {title}
        </h2>
        {text && (
          <p className="t-reading c-secondary" style={{ marginTop: 12 }}>
            {text}
          </p>
        )}
        {report.is_placeholder && (
          <p className="t-small-strong" style={{ marginTop: 8 }}>
            This is sample data, not a real analysis.
          </p>
        )}
        <Button
          variant="default"
          mt={12}
          leftSection={<Glyph icon={IconRefresh} size={16} />}
          onClick={onRunAgain}
        >
          Check again
        </Button>
      </div>
      {series.length > 0 && <PriceStrip label={label} series={series} estimate={estimate} />}
      <div>
        <h3 className="t-section" style={{ marginBottom: 4 }}>
          What we checked
        </h3>
        <Rows>
          {checks.map(({ question, answer }) => (
            <div key={question} className={classes.check}>
              <p className="t-body c-secondary">{question}</p>
              <p className="t-strong">{answer}</p>
            </div>
          ))}
        </Rows>
      </div>
    </>
  )
}

type SideColumnProps = {
  match: MatchListItem
  selection: Selection
  series: PriceSeries[]
  chance: number | null
}

function SideColumn({ match, selection, series, chance }: SideColumnProps) {
  const now = useNow()
  const kickoff = Date.parse(match.kickoff_iso)
  const lineupsAt = formatDayTime(new Date(kickoff - HOUR_MS).toISOString())
  const isOver = now >= kickoff
  const whenToLook = isOver
    ? 'The match has started, so its prices before kick-off no longer change.'
    : now >= kickoff - HOUR_MS
      ? 'Now, as lineups should be out. The match kicks off within the hour.'
      : `${lineupsAt}, when lineups are due. Put the match on your watchlist and we tell you if the verdict changes.`
  return (
    <Column>
      <Card padding="19px 19px 11px">
        <h2 className="t-section" style={{ marginBottom: 4 }}>
          Price against estimate
        </h2>
        <EstimateFigures series={series} chance={chance} />
        {chance === null && (
          <p className="t-caption c-tertiary" style={{ paddingBottom: 8 }}>
            {missingEstimate(selection, chance)}
          </p>
        )}
      </Card>
      <Card padding={19} gap={12}>
        <h2 className="t-section">When to look again</h2>
        <p className="t-body c-secondary">{whenToLook}</p>
        {!isOver && (
          <div>
            <WatchButton matchId={match.id} selection={selection} label="Tell me if it changes" />
          </div>
        )}
      </Card>
      <Card padding={19} gap={12}>
        <h2 className="t-section">Want the full reasoning?</h2>
        <p className="t-body c-secondary">
          Deep analysis runs all five agents, takes a minute or two and cites its sources.
        </p>
        <div>
          <Button
            component={Link}
            to={withMatch(PATHS.deep, match.id, { selection })}
            leftSection={<Glyph icon={IconStack2} size={16} />}
          >
            Run deep analysis
          </Button>
        </div>
      </Card>
    </Column>
  )
}

type AllMarketsProps = {
  matchId: string
  prices: MatchPrices
  selection: Selection
  onSelect: (selection: Selection) => void
}

function AllMarkets({ matchId, prices, selection, onSelect }: AllMarketsProps) {
  const { find } = useKnownAnalyses(matchId)
  const bookmakers = Math.max(...SELECTIONS.map((one) => prices[one].length))
  return (
    <Card padding={0}>
      <div style={{ padding: '15px 19px 12px' }}>
        <SectionTitle aside={bookmakers > 0 && `Average of ${plural(bookmakers, 'bookmaker')}`}>
          All markets for this match
        </SectionTitle>
      </div>
      <div className={ui.tableScroll}>
        <table className={ui.table}>
          <thead>
            <tr>
              <th>Market</th>
              <th>Outcome</th>
              <th data-right>Opened</th>
              <th data-right>Now</th>
              <th>Verdict</th>
              <th>In short</th>
            </tr>
          </thead>
          <tbody>
            {SELECTIONS.map((one) => {
              const { group, outcome } = SELECTION_INFO[one]
              const verdict = find(one)?.verdict
              return (
                <tr key={one} data-link className={classes.market}>
                  <td>
                    <button
                      type="button"
                      className={`${ui.cover} t-small-strong`}
                      aria-pressed={one === selection}
                      aria-label={`${MARKET_NAMES[group]}, ${outcome}`}
                      onClick={() => {
                        onSelect(one)
                        window.scrollTo({ top: 0 })
                      }}
                    >
                      {MARKET_NAMES[group]}
                    </button>
                  </td>
                  <td>{outcome}</td>
                  <td className="c-secondary" data-right>
                    {formatPrice(openingPrice(prices[one]))}
                  </td>
                  <td className="t-small-strong" data-right>
                    {formatPrice(averagePrice(prices[one]))}
                  </td>
                  <td>
                    {verdict ? (
                      <VerdictBadge verdict={verdict} />
                    ) : (
                      <span className="c-tertiary">Not checked</span>
                    )}
                  </td>
                  <td className="c-secondary">{movementText(prices[one])}</td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
    </Card>
  )
}
