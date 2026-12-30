import { Button, Group, NumberInput, Switch } from '@mantine/core'
import { IconRefresh, IconShare2, IconStack2, IconX } from '@tabler/icons-react'
import { useEffect, useEffectEvent, useState } from 'react'
import { Link, Navigate } from 'react-router'

import { ApiError } from '@/api/errors'
import type { AnalysisOut, MatchListItem, Selection } from '@/api/types'
import { EstimateFigures } from '@/components/EstimateFigures'
import { Glyph } from '@/components/icons'
import { LimitReached } from '@/components/LimitReached'
import { PageSkeleton } from '@/components/LoadingStates'
import { MarketControl, MatchPicker, OutcomeControl } from '@/components/MatchControls'
import { Narrative } from '@/components/Narrative'
import { AgentRail, Pipeline } from '@/components/Pipeline'
import { QueryError } from '@/components/QueryError'
import { ReportFeedback } from '@/components/ReportFeedback'
import { ReportView } from '@/components/ReportView'
import { Card, Column, Columns, EmptyState, Page, Rows } from '@/components/ui'
import ui from '@/components/ui.module.css'
import { VerdictBadge } from '@/components/VerdictBadge'
import { useDeepRun } from '@/hooks/useDeepRun'
import { useKnownAnalyses } from '@/hooks/useKnownAnalyses'
import { useMatchDetail } from '@/hooks/useMatchDetail'
import { useMatchOdds } from '@/hooks/useMatchOdds'
import { useReport } from '@/hooks/useReport'
import { useSelectedMatch } from '@/hooks/useSelectedMatch'
import {
  matchName,
  formatDayTime,
  formatSeconds,
  formatTime,
  lowerDay,
  plural,
} from '@/utils/format'
import { PATHS, withMatch } from '@/utils/links'
import { type AgentStep, agentSteps, estimatedChance, traceFromReport } from '@/utils/report'
import { marketAndOutcome } from '@/utils/selection'

import classes from './DeepPage.module.css'

const SUBTITLE = 'Five agents look for the reason behind a price and cite their sources'

export default function DeepPage() {
  const page = useSelectedMatch()
  const run = useDeepRun()
  const { match, selection, params } = page
  const analysisId = params.get('analysis')
  const running = run.request
  const isAsked = params.has('match')

  // The menu leads to the analysis that is running, whatever the match is.
  if (!isAsked && running && run.isStreaming) {
    const to = withMatch(PATHS.deep, running.match_id, { selection: running.selection })
    return <Navigate to={to} replace />
  }
  if (analysisId) {
    return <FinishedAnalysis analysisId={analysisId} shareToken={params.get('share')} />
  }
  if (!match) {
    return (
      <Page title="Deep analysis" subtitle={SUBTITLE}>
        {page.isPending && <PageSkeleton />}
        {page.error && (
          <Card>
            <QueryError
              title="The match could not be loaded"
              error={page.error}
              onRetry={page.refetch}
            />
          </Card>
        )}
        {!page.isPending && !page.error && (
          <Card>
            <EmptyState title="No upcoming matches" text="There is nothing to analyze yet." />
          </Card>
        )}
      </Page>
    )
  }
  const isThisRun = running?.match_id === match.id && running.selection === selection
  if (isThisRun && (run.isStreaming || run.trace.length > 0 || run.final)) {
    return <RunningAnalysis match={match} selection={selection} onDone={page.showAnalysis} />
  }
  return <StartAnalysis page={page} match={match} />
}

type StartProps = { page: ReturnType<typeof useSelectedMatch>; match: MatchListItem }

function StartAnalysis({ page, match }: StartProps) {
  const { selection, setMatch, setSelection } = page
  const run = useDeepRun()
  const [estimate, setEstimate] = useState<number | string>('')
  const { find } = useKnownAnalyses(match.id)
  const earlier = find(selection, 'deep')
  const isLimited = run.errorCode === 'rate_limited'

  const start = () =>
    run.start(
      {
        match_id: match.id,
        selection,
        depth_mode: 'deep',
        user_estimate: typeof estimate === 'number' ? estimate / 100 : null,
      },
      `${match.home_team} v ${match.away_team}`,
    )

  return (
    <Page
      title="Deep analysis"
      subtitle={SUBTITLE}
      about={`${match.home_team} v ${match.away_team}`}
    >
      <Group justify="space-between" gap={12}>
        <MatchPicker match={match} onChange={setMatch} />
        <Group gap={12}>
          <MarketControl value={selection} onChange={setSelection} />
          <OutcomeControl value={selection} onChange={setSelection} />
        </Group>
      </Group>
      {isLimited ? (
        <Card>
          <LimitReached depth="deep" message={run.error ?? ''} />
        </Card>
      ) : (
        <Columns side={392}>
          <Card padding={23} gap={24}>
            <div>
              <h2 className="t-page">
                {match.home_team} v {match.away_team}
              </h2>
              <p className="t-small c-secondary" style={{ marginTop: 4 }}>
                {marketAndOutcome(selection)}. Kicks off{' '}
                {lowerDay(formatDayTime(match.kickoff_iso))}.
              </p>
            </div>
            <Pipeline steps={agentSteps([], 'running')} />
            <div className={classes.start}>
              <NumberInput
                label="Your own estimate (optional)"
                description="How likely do you think it is? Calibration later shows how close you were."
                placeholder="For example 55"
                suffix="%"
                min={1}
                max={99}
                allowDecimal={false}
                clampBehavior="strict"
                value={estimate}
                onChange={setEstimate}
              />
              <Button leftSection={<Glyph icon={IconStack2} size={16} />} onClick={start}>
                Run deep analysis
              </Button>
            </div>
            {run.error && (
              <p
                role="alert"
                className="t-small"
                style={{ color: 'var(--odie-verdict-trap-text)' }}
              >
                {run.error}
              </p>
            )}
          </Card>
          <Column>
            <QuickVerdict matchId={match.id} selection={selection} />
            <Card padding={19} gap={12}>
              <h2 className="t-section">Already have a price?</h2>
              <p className="t-body c-secondary">
                Check it against the best one now, and see if your stake fits your risk profile.
              </p>
              <div>
                <Button
                  component={Link}
                  to={`${PATHS.slip}?${new URLSearchParams({ match: match.id, selection })}`}
                  variant="default"
                >
                  Check my odds
                </Button>
              </div>
            </Card>
            {earlier && (
              <Card padding={19} gap={12}>
                <h2 className="t-section">You have analyzed this before</h2>
                <p className="t-body c-secondary">
                  {formatDayTime(earlier.createdAt)}. The price may have moved since.
                </p>
                <div>
                  <Button
                    component={Link}
                    to={withMatch(PATHS.deep, match.id, { selection, analysis: earlier.id })}
                    variant="default"
                  >
                    Read the report
                  </Button>
                </div>
              </Card>
            )}
          </Column>
        </Columns>
      )}
    </Page>
  )
}

function QuickVerdict({ matchId, selection }: { matchId: string; selection: Selection }) {
  const known = useKnownAnalyses(matchId).find(selection)
  return (
    <Card padding={19} gap={12}>
      <h2 className="t-section">Quick verdict so far</h2>
      {known ? (
        <>
          <div>
            <VerdictBadge verdict={known.verdict} />
          </div>
          <p className="t-body c-secondary">
            The deep analysis may confirm this or change it. The final verdict comes from the Risk
            Manager.
          </p>
        </>
      ) : (
        <p className="t-body c-secondary">There is no quick verdict on this price yet.</p>
      )}
    </Card>
  )
}

type RunningProps = {
  match: MatchListItem
  selection: Selection
  onDone: (analysisId: string) => void
}

function RunningAnalysis({ match, selection, onDone }: RunningProps) {
  const run = useDeepRun()
  const { final, isStreaming, error, startedAt } = run
  const steps = agentSteps(run.trace, isStreaming ? 'running' : run.final ? 'finished' : 'stopped')
  const { data: odds } = useMatchOdds(match.id)
  const lastTick = odds?.ticks
    .map((tick) => tick.timestamp_iso)
    .toSorted()
    .at(-1)

  // From here on, it is a saved analysis like any other.
  const showReport = useEffectEvent((analysisId: string) => {
    onDone(analysisId)
    run.clear()
  })
  useEffect(() => {
    if (final) showReport(final.analysis_id)
  }, [final])

  const again = () =>
    run.request && run.start(run.request, `${match.home_team} v ${match.away_team}`)

  return (
    <Page
      title="Deep analysis"
      about={`${match.home_team} v ${match.away_team}`}
      subtitle={
        startedAt
          ? `Started at ${formatTime(new Date(startedAt).toISOString())}, usually takes a minute or two`
          : undefined
      }
    >
      <Columns side={392}>
        <Card padding={23} gap={24}>
          <div className={ui.titleRow}>
            <div>
              <h2 className="t-page">
                {match.home_team} v {match.away_team}
              </h2>
              <p className="t-small c-secondary" style={{ marginTop: 4 }}>
                {marketAndOutcome(selection)}. Kicks off{' '}
                {lowerDay(formatDayTime(match.kickoff_iso))}.
              </p>
            </div>
            {isStreaming && (
              <Button
                variant="default"
                leftSection={<Glyph icon={IconX} size={16} />}
                onClick={run.stop}
              >
                Stop analysis
              </Button>
            )}
          </div>
          <Pipeline steps={steps} />
          {!isStreaming && !final && (
            <div role="alert" style={{ display: 'grid', gap: 12 }}>
              <div>
                <h3 className="t-section">The analysis stopped</h3>
                <p className="t-body c-secondary">
                  {error ?? 'You stopped it.'} Trying again starts from the beginning.
                </p>
              </div>
              <Group gap={8}>
                <Button leftSection={<Glyph icon={IconRefresh} size={16} />} onClick={again}>
                  Try again
                </Button>
                <Button variant="default" onClick={run.clear}>
                  Close
                </Button>
              </Group>
            </div>
          )}
          <Findings steps={steps} />
          {run.narrativeSoFar && (
            <section>
              <h2 className="t-section" style={{ marginBottom: 8 }}>
                The report so far
              </h2>
              <Narrative text={run.narrativeSoFar} isStreaming={isStreaming} />
            </section>
          )}
        </Card>
        <Column>
          <QuickVerdict matchId={match.id} selection={selection} />
          <Card padding={19}>
            <h2 className="t-section" style={{ marginBottom: 4 }}>
              Sources kept so far
            </h2>
            <Rows>
              {odds && lastTick && (
                <div className={classes.source}>
                  <p className="t-small-medium">
                    Price feed from {plural(odds.bookmakers.length, 'bookmaker')}
                  </p>
                  <p className="t-caption c-secondary">Until {lowerDay(formatDayTime(lastTick))}</p>
                </div>
              )}
              <p className={`${classes.source} t-small c-secondary`}>
                News articles are listed once the report is done.
              </p>
            </Rows>
          </Card>
          <Card padding={19} gap={12}>
            <h2 className="t-section">You can leave this page</h2>
            <p className="t-body c-secondary">
              The analysis keeps running while Odie is open in this tab, and the report is saved in
              History.
            </p>
            <Switch
              label="Alert me when it is ready"
              labelPosition="left"
              checked={run.alertWhenReady}
              onChange={(event) => run.setAlertWhenReady(event.currentTarget.checked)}
              styles={{ body: { justifyContent: 'space-between' } }}
            />
          </Card>
        </Column>
      </Columns>
    </Page>
  )
}

function Findings({ steps }: { steps: AgentStep[] }) {
  return (
    <section aria-live="polite">
      <h2 className="t-section">Findings so far</h2>
      <Rows>
        {steps.map(({ node, name, state, did, will, does, item }) => {
          const isWaiting = ['queued', 'skipped', 'not-started'].includes(state)
          return (
            <div key={node} className={`${classes.finding} ${isWaiting ? 'c-secondary' : ''}`}>
              <h3 className="t-strong">{name}</h3>
              <div>
                <p className="t-body">
                  {state === 'done' && did}
                  {state === 'running' && `${does}.`}
                  {state === 'failed' && 'This step did not finish.'}
                  {isWaiting && will}
                </p>
                {item?.summary && (
                  <p className="t-small c-secondary" style={{ marginTop: 8 }}>
                    {item.summary}
                  </p>
                )}
              </div>
            </div>
          )
        })}
      </Rows>
    </section>
  )
}

function FinishedAnalysis({
  analysisId,
  shareToken,
}: {
  analysisId: string
  shareToken: string | null
}) {
  const { data, error, isFetching, refetch } = useReport(analysisId, shareToken)
  if (data) return <Report analysis={data} isOwn={shareToken === null} />
  const isMissing = error instanceof ApiError && error.status === 404
  return (
    <Page title="Deep analysis" subtitle={SUBTITLE}>
      {!error && <PageSkeleton />}
      {error && (
        <Card>
          {isMissing ? (
            <EmptyState
              title="This analysis does not exist"
              text="It was deleted, or it belongs to someone else."
              action={
                <Button component={Link} to={PATHS.history} variant="default">
                  Open history
                </Button>
              }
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
    </Page>
  )
}

function Report({ analysis, isOwn }: { analysis: AnalysisOut; isOwn: boolean }) {
  const { data: match } = useMatchDetail(analysis.match_id)
  const { prices } = useMatchOdds(analysis.match_id)
  const series = prices[analysis.selection]
  const { report, share_token: shareToken } = analysis
  const trace = traceFromReport(report)
  const took = formatSeconds(analysis.latency_ms)
  const chance = estimatedChance(report)
  const ownEstimate = report.meta?.user_estimate

  return (
    <Page
      title="Deep analysis"
      about={matchName(analysis.match_label)}
      subtitle={`Finished ${lowerDay(formatDayTime(analysis.created_at_iso))}${took && `, took ${took}`}`}
    >
      <Columns side={360} gap={20}>
        <Column>
          <ReportView
            analysis={analysis}
            kickoff={match?.kickoff_iso}
            series={series}
            showStake={isOwn}
            action={
              shareToken && (
                <Button
                  component={Link}
                  to={
                    isOwn
                      ? `${PATHS.shared}?analysis=${analysis.id}`
                      : `/report/${encodeURIComponent(shareToken)}`
                  }
                  variant="default"
                  leftSection={<Glyph icon={IconShare2} size={16} />}
                >
                  Share report
                </Button>
              )
            }
          />
          {isOwn && <ReportFeedback key={analysis.id} analysisId={analysis.id} />}
        </Column>
        <Column>
          <Card padding="19px 19px 11px">
            <h2 className="t-section" style={{ marginBottom: 8 }}>
              Price against estimate
            </h2>
            <EstimateFigures
              series={series}
              chance={chance}
              confidence={analysis.confidence}
              ownEstimate={isOwn ? ownEstimate : null}
            />
          </Card>
          <Card padding={19} gap={16}>
            <h2 className="t-section">How this was made</h2>
            {trace.length > 0 ? (
              <AgentRail steps={agentSteps(trace, 'finished')} />
            ) : (
              <p className="t-body c-secondary">The steps of this analysis were not recorded.</p>
            )}
          </Card>
          {isOwn && (
            <Group gap={8}>
              <Button
                component={Link}
                to={withMatch(PATHS.deep, analysis.match_id, { selection: analysis.selection })}
                variant="default"
              >
                Analyze again
              </Button>
            </Group>
          )}
          <p className="t-caption c-tertiary">
            This report explains a price. It is not betting advice, and Odie never places bets.
          </p>
        </Column>
      </Columns>
    </Page>
  )
}
