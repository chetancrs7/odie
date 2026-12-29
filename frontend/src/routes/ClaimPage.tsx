import { Button, Loader, Select, Textarea, TextInput } from '@mantine/core'
import { IconCheck, IconHelp, IconMessageQuestion, type Icon, IconX } from '@tabler/icons-react'
import { useQueryClient } from '@tanstack/react-query'
import { useEffect, useEffectEvent, useState } from 'react'
import { Link, useSearchParams } from 'react-router'

import type { AnalysisOut, Selection } from '@/api/types'
import { useAuth } from '@/auth/useAuth'
import { Glyph } from '@/components/icons'
import { LimitReached } from '@/components/LimitReached'
import { PageSkeleton } from '@/components/LoadingStates'
import { MatchPicker } from '@/components/MatchControls'
import { Pipeline } from '@/components/Pipeline'
import { QueryError } from '@/components/QueryError'
import { Card, Column, Columns, EmptyState, Page, Rows } from '@/components/ui'
import ui from '@/components/ui.module.css'
import { useAnalyzeStream } from '@/hooks/useAnalyzeStream'
import { useUpcomingMatches } from '@/hooks/useMatchesList'
import { reportQuery, useReport } from '@/hooks/useReport'
import {
  type Finding,
  loadRecentClaims,
  readClaim,
  type RecentClaim,
  saveRecentClaim,
} from '@/utils/claims'
import { formatDay, formatDayTime, lowerDay, matchName } from '@/utils/format'
import { analysisPath, PATHS } from '@/utils/links'
import { agentSteps } from '@/utils/report'
import { SELECTION_INFO, SELECTIONS } from '@/utils/selection'
import { findMatch, findSelection } from '@/utils/slip'

import classes from './ClaimPage.module.css'

const MAX_CLAIM = 500

// The API does not judge whether a claim is true, only whether the price already reflects it.
const FINDINGS: Record<
  Finding,
  { label: string; title: string; icon: Icon; look: 'ink' | 'outline' | 'subtle' }
> = {
  priced_in: {
    label: 'Already in the price',
    title: 'The bookmakers already know this',
    icon: IconCheck,
    look: 'ink',
  },
  partly: {
    label: 'Partly in the price',
    title: 'The price reflects a part of this',
    icon: IconCheck,
    look: 'outline',
  },
  not_priced_in: {
    label: 'Not in the price',
    title: 'The price has not moved on this',
    icon: IconX,
    look: 'outline',
  },
  unknown: {
    label: 'Cannot tell',
    title: 'We found nothing to check this against',
    icon: IconHelp,
    look: 'subtle',
  },
}

const LOOKS = {
  ink: { background: 'var(--odie-bg-ink)', color: 'var(--odie-text-on-ink)' },
  outline: {
    background: 'var(--odie-bg-surface)',
    boxShadow: 'inset 0 0 0 1px var(--odie-text-primary)',
  },
  subtle: {
    background: 'var(--odie-bg-subtle)',
    boxShadow: 'inset 0 0 0 1px var(--odie-border-strong)',
    color: 'var(--odie-text-secondary)',
  },
}

function FindingBadge({ finding }: { finding: Finding }) {
  const { label, icon, look } = FINDINGS[finding]
  return (
    <span className={`${ui.badge} t-caption-strong`} style={LOOKS[look]}>
      <Glyph icon={icon} size={14} />
      {label}
    </span>
  )
}

function rememberClaim(analysis: AnalysisOut, subject: string | null): RecentClaim[] {
  const result = readClaim(analysis.report)
  if (!result) return loadRecentClaims(subject)
  return saveRecentClaim(subject, {
    analysisId: analysis.id,
    claim: result.claim,
    matchId: analysis.match_id,
    selection: analysis.selection,
    finding: result.finding,
    at: analysis.created_at_iso,
  })
}

export default function ClaimPage() {
  const { subject } = useAuth()
  const { data } = useUpcomingMatches()
  const matches = data?.items ?? []
  const [params, setParams] = useSearchParams()
  const analysisId = params.get('analysis')
  const [claim, setClaim] = useState('')
  const [origin, setOrigin] = useState('')
  const [pickedMatch, setPickedMatch] = useState<string | null>(null)
  const [pickedSelection, setPickedSelection] = useState<Selection | null>(null)
  const [recent, setRecent] = useState(() => loadRecentClaims(subject))

  // What the text says, until the user chooses something else
  const match = pickedMatch
    ? matches.find(({ id }) => id === pickedMatch)
    : (findMatch(claim, matches) ?? undefined)
  const selection = pickedSelection ?? findSelection(claim, match) ?? '1x2_home'

  const stream = useAnalyzeStream()
  const { final, cancel } = stream
  const report = useReport(analysisId)
  const queryClient = useQueryClient()
  const onFinal = useEffectEvent((id: string) => {
    void queryClient.invalidateQueries({ queryKey: ['analyses'] })
    setParams({ analysis: id }, { replace: true })
    queryClient
      .fetchQuery(reportQuery(id))
      .then((analysis) => setRecent(rememberClaim(analysis, subject)))
      // The page itself shows why the report could not be loaded.
      .catch(() => undefined)
  })
  useEffect(() => {
    if (final) onFinal(final.analysis_id)
  }, [final])
  useEffect(() => cancel, [cancel])

  const start = () => {
    if (!match || !claim.trim()) return
    setParams({}, { replace: true })
    stream.start({
      match_id: match.id,
      selection,
      depth_mode: 'deep',
      user_claim: claim.trim(),
    })
  }

  return (
    <Page
      title="Claim check"
      subtitle="Tests what someone said about a match against prices and dated news"
    >
      <Columns side={392} sideOn="left">
        <Column>
          <Card padding={19} gap={16}>
            <h2 className="t-section">The claim</h2>
            <Textarea
              label="What did they say?"
              placeholder="For example: their first-choice keeper is out"
              maxLength={MAX_CLAIM}
              value={claim}
              onChange={(event) => setClaim(event.currentTarget.value)}
              styles={{ input: { height: 112 } }}
            />
            <MatchPicker
              label="Which match?"
              match={match}
              onChange={setPickedMatch}
              width="100%"
            />
            <Select
              label="Which price would it move?"
              data={SELECTIONS.map((value) => ({ value, label: SELECTION_INFO[value].label }))}
              value={selection}
              onChange={(value) => setPickedSelection(value as Selection)}
            />
            <TextInput
              label="Where did you see it? (optional)"
              placeholder="A group chat"
              value={origin}
              onChange={(event) => setOrigin(event.currentTarget.value)}
              description="Only for you. It is not sent."
            />
            <div>
              <Button
                leftSection={<Glyph icon={IconMessageQuestion} size={16} />}
                disabled={!match || !claim.trim()}
                loading={stream.isStreaming}
                onClick={start}
              >
                Check claim
              </Button>
            </div>
          </Card>
          {recent.length > 0 && (
            <Card padding="19px 19px 8px">
              <h2 className="t-section">Recent checks</h2>
              <Rows>
                {recent.map((item) => (
                  <div key={item.analysisId} className={classes.recent}>
                    <Link
                      to={`${PATHS.claim}?analysis=${item.analysisId}`}
                      className={`${classes.quote} t-body`}
                      style={{ textDecoration: 'none' }}
                    >
                      “{item.claim}”
                    </Link>
                    <div className={classes.recentRow}>
                      <FindingBadge finding={item.finding} />
                      <span className="t-small c-secondary">{formatDay(item.at)}</span>
                    </div>
                  </div>
                ))}
              </Rows>
            </Card>
          )}
        </Column>
        <Column>
          {stream.isStreaming ? (
            <Card padding={23} gap={24}>
              <div className={ui.titleRow}>
                <div>
                  <h2 className="t-page">Checking the claim</h2>
                  <p className="t-small c-secondary" role="status">
                    This runs a deep analysis and takes a minute or two. Stay on this page.
                  </p>
                </div>
                <Button variant="default" onClick={cancel}>
                  Stop
                </Button>
              </div>
              <Pipeline steps={agentSteps(stream.trace, 'running')} />
              <Loader size={20} color="var(--odie-text-primary)" aria-hidden="true" />
            </Card>
          ) : stream.errorCode === 'rate_limited' ? (
            <Card>
              <LimitReached depth="deep" message={stream.error ?? ''} />
            </Card>
          ) : stream.error ? (
            <Card>
              <div role="alert">
                <EmptyState
                  title="The check did not finish"
                  text={stream.error}
                  action={<Button onClick={start}>Try again</Button>}
                />
              </div>
            </Card>
          ) : analysisId && report.isPending ? (
            <PageSkeleton />
          ) : analysisId && report.error ? (
            <Card>
              <QueryError
                title="The check could not be loaded"
                error={report.error}
                onRetry={() => void report.refetch()}
              />
            </Card>
          ) : report.data ? (
            <Result analysis={report.data} />
          ) : (
            <Card>
              <EmptyState
                icon={<Glyph icon={IconMessageQuestion} size={24} />}
                title="The result will appear here"
                text="Odie looks for dated news about the claim, and whether the price moved after it."
              />
            </Card>
          )}
          <Card padding="19px 23px">
            <h2 className="t-section">What we can and cannot check</h2>
            <p className="t-body c-secondary" style={{ marginTop: 6 }}>
              We compare a claim with dated news and with the time the price moved. We cannot test
              whether it is true, and mark it “Cannot tell” when it is an opinion or when no news
              matches it.
            </p>
          </Card>
        </Column>
      </Columns>
    </Page>
  )
}

function Result({ analysis }: { analysis: AnalysisOut }) {
  const result = readClaim(analysis.report)
  if (!result) {
    return (
      <Card>
        <EmptyState
          title="This analysis has no claim"
          text="Write a claim on this page to have it checked."
        />
      </Card>
    )
  }
  const { claim, finding, reasoning, uncertainty, sources } = result
  return (
    <>
      <Card padding={23}>
        <div aria-live="polite">
          <h2 className="t-page">{FINDINGS[finding].title}</h2>
          <p className="t-reading c-secondary" style={{ marginTop: 8 }}>
            {matchName(analysis.match_label)},{' '}
            {SELECTION_INFO[analysis.selection].label.toLowerCase()}. Checked{' '}
            {lowerDay(formatDayTime(analysis.created_at_iso))}.
          </p>
        </div>
        <div className={classes.part}>
          <div className={classes.partHead}>
            <h3 className={`${classes.quote} t-strong`}>“{claim}”</h3>
            <FindingBadge finding={finding} />
          </div>
          <p className="t-body">{reasoning}</p>
          {sources.length === 0 && (
            <p className="t-small c-secondary" style={{ marginTop: 8 }}>
              No source found
            </p>
          )}
          {sources.map(({ title, source, publishedAt, url }) => (
            <p key={title} className="t-small c-secondary" style={{ marginTop: 8 }}>
              Source:{' '}
              {url ? (
                <a href={url} target="_blank" rel="noreferrer">
                  {title}
                </a>
              ) : (
                title
              )}
              {source && `, ${source}`}
              {publishedAt && `, ${lowerDay(formatDayTime(publishedAt))}`}
            </p>
          ))}
        </div>
        <Button component={Link} to={analysisPath(analysis)} variant="default" mt={16}>
          Read the whole analysis
        </Button>
      </Card>
      {uncertainty && (
        <Card padding="19px 23px">
          <h2 className="t-section">What is still uncertain</h2>
          <p className="t-reading" style={{ marginTop: 6 }}>
            {uncertainty}
          </p>
        </Card>
      )}
    </>
  )
}
