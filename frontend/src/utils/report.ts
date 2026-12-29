import type { Citation, NodeTraceEntry, ReportJson, Selection, Verdict } from '@/api/types'

export type TraceItem = {
  node: string
  /** Sent by the API while an analysis runs */
  label?: string
  status: NodeTraceEntry['status'] | 'running'
  summary?: string
  duration_ms?: number
  /** Only while an analysis runs here */
  startedAt?: number
}

/** The steps of a deep analysis, in the order in which they run */
export const AGENTS = [
  {
    node: 'data_hunter',
    name: 'Data Hunter',
    does: 'Collects match, odds and news',
    will: 'Will collect the prices and dated news for this match.',
    did: 'Collected the match, its prices and the news about it.',
  },
  {
    node: 'quant',
    name: 'Quant',
    does: 'Estimates the chances',
    will: 'Will estimate the chance of each outcome.',
    did: 'Estimated the chance of this outcome.',
  },
  {
    node: 'line_analyst',
    name: 'Line Analyst',
    does: 'Explains the odds movement',
    will: 'Will look for the cause of each price change.',
    did: 'Compared the price changes with the news.',
  },
  {
    node: 'risk_manager',
    name: 'Risk Manager',
    does: 'Chooses the verdict',
    will: 'Will compare the price, the estimate and our confidence, then choose one of the four verdicts.',
    did: 'Compared the price with the estimate and chose the verdict.',
  },
  {
    node: 'synthesizer',
    name: 'Report',
    does: 'Writes the sourced report',
    will: 'Will write the report and list its sources.',
    did: 'Wrote the report and listed its sources.',
  },
] as const

type Agent = (typeof AGENTS)[number]
export type AgentState = 'done' | 'running' | 'queued' | 'failed' | 'skipped' | 'not-started'
export type RunPhase = 'running' | 'stopped' | 'finished'
export type AgentStep = Agent & { state: AgentState; item?: TraceItem }

/**
 * Match what the API reports with the five agents. The phase tells an agent that is still to come
 * from one that was not needed, as when the odds have barely moved.
 */
export function agentSteps(trace: TraceItem[], phase: RunPhase): AgentStep[] {
  return AGENTS.map((agent) => {
    const item = trace.findLast(({ node }) => node === agent.node)
    return { ...agent, item, state: stateOf(item, phase) }
  })
}

const WITHOUT_NEWS = { running: 'queued', stopped: 'not-started', finished: 'skipped' } as const

function stateOf(item: TraceItem | undefined, phase: RunPhase): AgentState {
  if (!item) return WITHOUT_NEWS[phase]
  if (item.status === 'running') return phase === 'running' ? 'running' : 'failed'
  return { ok: 'done', error: 'failed', skipped: 'skipped' }[item.status] as AgentState
}

/** Empty for sample analyses, which no agent has worked on. */
export function traceFromReport(report: ReportJson): TraceItem[] {
  return report.meta?.trace ?? []
}

/**
 * Odie's own chance for the analyzed outcome, or null. The model only covers the match result.
 * For the other markets the API repeats the chance in the price, which is no estimate.
 */
export function estimatedChance(report: ReportJson | undefined): number | null {
  const baseline = report?.meta?.quant_baseline
  const chance = baseline?.selection_prob
  const hasModel = typeof baseline?.model_version === 'string' && baseline.is_fallback !== true
  return hasModel && typeof chance === 'number' && chance > 0 ? chance : null
}

/** Why there is no estimate, or null if there is one */
export function missingEstimate(selection: Selection, chance: number | null): string | null {
  if (chance !== null) return null
  return selection.startsWith('1x2')
    ? 'A deep analysis adds Odie’s own estimate.'
    : 'Odie only makes its own estimate for the match result.'
}

const HEADLINES: Record<Verdict, string> = {
  VALUE: 'The price looks better than our estimate',
  TRAP_PASS: 'The price looks worse than it should',
  WAIT: 'The price has not settled yet',
  NO_SIGNAL: 'Nothing meaningful has changed',
}
const LONGEST_HEADLINE = 90

const WITHOUT_TEXT =
  'The explanation could not be written this time, so this verdict comes from the numbers alone. Analyze the match again later for the full text.'

/** The API then sends a technical note in place of the text. */
export function isWithoutText(report: ReportJson): boolean {
  return /^LLM unavailable/.test(report.summary ?? '')
}

/** Use the first sentence of the summary as the headline, if it is short enough. */
export function headline(report: ReportJson, verdict: Verdict): { title: string; text: string } {
  if (isWithoutText(report)) {
    return { title: HEADLINES[verdict] ?? HEADLINES.NO_SIGNAL, text: WITHOUT_TEXT }
  }
  const summary = report.summary?.trim() ?? ''
  const [, first = summary, rest = ''] = /^(.+?[.!?])\s+(.+)$/s.exec(summary) ?? []
  if (first && first.length <= LONGEST_HEADLINE) {
    return { title: first.replace(/\.$/, ''), text: rest }
  }
  return { title: HEADLINES[verdict] ?? HEADLINES.NO_SIGNAL, text: summary }
}

export type Source = {
  number: number
  title: string
  /** The publisher, or how a past movement compares */
  detail: string
  /** Null if the address is missing or not a normal web address */
  url: string | null
  publishedAt: string | null
}

/** The report refers to its sources by their position, so each one keeps its number. */
export function toSources(citations: Citation[] = []): Source[] {
  const seen = new Set<string>()
  return citations.flatMap((citation, index) => {
    const title = citation.title ?? citation.summary ?? citation.source
    if (!title) return []
    const url = webAddress(citation.url)
    const key = url ?? title
    if (seen.has(key)) return []
    seen.add(key)
    return [
      {
        number: index + 1,
        title,
        detail: citation.kind === 'precedent' ? 'A similar past movement' : (citation.source ?? ''),
        url,
        publishedAt: citation.published_at ?? null,
      },
    ]
  })
}

function webAddress(url: string | null | undefined): string | null {
  return url && /^https?:\/\//i.test(url) ? url : null
}

export type DatedNews = { at: number; title: string; source: string; url: string | null }

/** News about the match itself, oldest first. Related news is about other matches. */
export function datedNews(citations: Citation[] = []): DatedNews[] {
  return toSources(citations.filter(({ kind }) => kind === 'news' || kind === 'claim_news'))
    .flatMap(({ title, detail, url, publishedAt }) => {
      const at = Date.parse(publishedAt ?? '')
      return Number.isFinite(at) ? [{ at, title, source: detail, url }] : []
    })
    .sort((a, b) => a.at - b.at)
}
