import type { ReactNode } from 'react'

import type { AnalysisOut } from '@/api/types'
import type { PriceSeries } from '@/utils/prices'
import { averagePrice, chanceInPrice, openingPrice } from '@/utils/prices'
import {
  formatChance,
  formatDayTime,
  formatPrice,
  formatTime,
  lowerDay,
  matchName,
} from '@/utils/format'
import { estimatedChance, headline, isWithoutText, type Source, toSources } from '@/utils/report'
import { readBet } from '@/utils/bets'
import { readClaim } from '@/utils/claims'
import { SELECTION_INFO } from '@/utils/selection'

import { BetFigures } from './BetFigures'
import { ChanceChart } from './ChanceChart'
import { ClaimDetails } from './ClaimDetails'
import { Narrative } from './Narrative'
import { PitchLines } from './Pitch'
import classes from './ReportView.module.css'
import { Rows } from './ui'
import { VerdictBadge } from './VerdictBadge'

const HOUR_MS = 60 * 60 * 1000

type Props = {
  analysis: AnalysisOut
  /** Unknown for matches of the past that the API no longer lists */
  kickoff: string | undefined
  /** Empty while the prices are loading, or if there are none */
  series: PriceSeries[]
  action?: ReactNode
  /** Only for the owner. Readers of a shared report do not see the stake. */
  showStake?: boolean
  /** When there is no other heading on the page */
  isPageTitle?: boolean
}

/** A finished analysis, the same for its owner and for readers of a shared link */
export function ReportView({ analysis, kickoff, series, action, showStake, isPageTitle }: Props) {
  const Heading = isPageTitle ? 'h1' : 'h2'
  const { report, verdict, selection, match_label, league } = analysis
  const { title, text } = headline(report, verdict)
  const { label } = SELECTION_INFO[selection]
  const when = kickoff ? `, ${lowerDay(formatDayTime(kickoff))}` : ''
  const narrative = (!isWithoutText(report) && report.narrative?.trim()) || text
  const sources = toSources(report.citations)
  const bet = readBet(report)
  const claim = readClaim(report)
  const facts = [
    ...changesOfMind(analysis, kickoff, series),
    ...(report.risk_notes ?? []).map((note) => ({ name: 'Risk', text: note })),
  ]
  const cases = [
    ...(report.bull_case ?? []).map((point) => ({ name: 'For', text: point })),
    ...(report.bear_case ?? []).map((point) => ({ name: 'Against', text: point })),
  ]

  return (
    <article className={classes.report}>
      <header className={classes.header}>
        <PitchLines part="goal" />
        <div className={classes.top}>
          <VerdictBadge verdict={verdict} />
          {action}
        </div>
        <Heading className={`${classes.title} t-report`}>{title}</Heading>
        <p className="t-small c-secondary">
          {matchName(match_label)}, {league}
          {when}. Market: {label.toLowerCase()}.
        </p>
        {analysis.is_placeholder && (
          <p className="t-small-strong" style={{ marginTop: 8 }}>
            This is sample data, not a real analysis.
          </p>
        )}
      </header>
      <div className={classes.body}>
        {typeof report.quick_mode_note === 'string' && (
          <p className={`${classes.note} t-small`}>
            This is a quick analysis. A deep one adds the full reasoning and its sources.
          </p>
        )}
        {bet && (
          <section>
            <h2 className="t-section">{showStake ? 'Your bet' : 'The bet that was checked'}</h2>
            <BetFigures bet={bet} showStake={showStake} />
          </section>
        )}
        {claim && (
          <section>
            <h2 className="t-section">The claim that was checked</h2>
            <ClaimDetails result={claim} />
            {claim.uncertainty && (
              <p className="t-small c-secondary" style={{ marginTop: 8 }}>
                Still uncertain: {claim.uncertainty}
              </p>
            )}
          </section>
        )}
        {narrative && (
          <section>
            <h2 className="t-section">Why the odds moved</h2>
            <Narrative text={narrative} />
          </section>
        )}
        <PriceSection analysis={analysis} series={series} />
        {cases.length > 0 && <Facts title="What speaks for and against it" items={cases} />}
        {facts.length > 0 && <Facts title="What would change this verdict" items={facts} />}
        <section>
          <h2 className="t-section">Sources</h2>
          {sources.length > 0 ? (
            <SourceList sources={sources} />
          ) : (
            <p className="t-body c-secondary">No news source was used for this analysis.</p>
          )}
        </section>
      </div>
    </article>
  )
}

function PriceSection({ analysis, series }: Pick<Props, 'analysis' | 'series'>) {
  const opened = chanceInPrice(openingPrice(series))
  const now = chanceInPrice(averagePrice(series))
  if (opened === null || now === null) return null
  const estimate = estimatedChance(analysis.report)
  const outcome = SELECTION_INFO[analysis.selection].label.toLowerCase()
  const points = Math.abs((now - opened) * 100).toFixed(1)
  return (
    <section>
      <h2 className="t-section">What changed in the price</h2>
      <p className="t-reading" style={{ marginBottom: 8 }}>
        {points === '0.0'
          ? `The chance in the price has stayed at ${formatChance(now)}.`
          : `The chance in the price ${now > opened ? 'rose' : 'fell'} by ${points} points to ${formatChance(now)}.`}{' '}
        {estimate !== null && `Our own estimate is ${formatChance(estimate)}.`}
      </p>
      <ChanceChart outcome={outcome} opened={opened} now={now} estimate={estimate} />
    </section>
  )
}

type Fact = { name: string; text: string }

function changesOfMind(
  { report, verdict }: AnalysisOut,
  kickoff: string | undefined,
  series: PriceSeries[],
): Fact[] {
  const facts: Fact[] = []
  const estimate = estimatedChance(report)
  const average = averagePrice(series)
  if (estimate !== null && average !== null) {
    const fair = 1 / estimate
    const text =
      verdict === 'VALUE'
        ? `The average falls to ${formatPrice(fair)}, where our estimate sits.`
        : `The average rises clearly above ${formatPrice(fair)}, where our estimate sits.`
    facts.push({ name: 'The price', text })
  }
  if (kickoff && Date.parse(kickoff) - HOUR_MS > Date.now()) {
    const due = new Date(Date.parse(kickoff) - HOUR_MS).toISOString()
    facts.push({
      name: 'The timing',
      text: `Confirmed lineups are usually out by ${formatTime(due)}, one hour before kick-off.`,
    })
  }
  return facts
}

function Facts({ title, items }: { title: string; items: Fact[] }) {
  return (
    <section>
      <h2 className="t-section">{title}</h2>
      <Rows>
        {items.map(({ name, text }, index) => (
          <div key={text} className={classes.fact}>
            {/* The name once for a group of points */}
            <h3 className="t-strong">{items[index - 1]?.name === name ? '' : name}</h3>
            <p className="t-body c-secondary">{text}</p>
          </div>
        ))}
      </Rows>
    </section>
  )
}

export function SourceList({ sources }: { sources: Source[] }) {
  return (
    <ol>
      {sources.map(({ number, title, detail, url, publishedAt }) => (
        <li key={number} className={classes.source}>
          <span className="t-small-strong">{number}</span>
          <span className="t-small-medium">
            {url ? (
              <a href={url} target="_blank" rel="noreferrer">
                {title}
              </a>
            ) : (
              title
            )}
            {detail && detail !== title && <span className="c-secondary">, {detail}</span>}
          </span>
          <span className="t-small c-secondary">
            {publishedAt ? formatDayTime(publishedAt) : 'No date'}
          </span>
        </li>
      ))}
    </ol>
  )
}
