import type { ReportJson, Selection } from '@/api/types'

/** What the API found out about a claim */
export type ClaimResult = {
  claim: string
  finding: Finding
  reasoning: string
  uncertainty: string
  sources: { title: string; source: string; publishedAt: string | null; url: string | null }[]
}

export type Finding = 'priced_in' | 'partly' | 'not_priced_in' | 'unknown'

const FINDINGS: Record<string, Finding> = {
  already_priced_in: 'priced_in',
  partially_priced_in: 'partly',
  not_priced_in: 'not_priced_in',
}

const text = (value: unknown): string => (typeof value === 'string' ? value : '')

/** Null if the report has no answer to a claim */
export function readClaim(report: ReportJson): ClaimResult | null {
  const analysis = report.meta?.claim_analysis
  if (!analysis) return null
  const news = Array.isArray(analysis.matched_news) ? (analysis.matched_news as unknown[]) : []
  return {
    claim: text(analysis.claim_text),
    finding: FINDINGS[text(analysis.status)] ?? 'unknown',
    reasoning: text(analysis.reasoning),
    uncertainty: text(analysis.remaining_uncertainty),
    sources: news.flatMap((item) => {
      if (typeof item !== 'object' || item === null) return []
      const { title, source, published_at_iso, url } = item as Record<string, unknown>
      if (!text(title)) return []
      return [
        {
          title: text(title),
          source: text(source),
          publishedAt: text(published_at_iso) || null,
          url: /^https?:\/\//i.test(text(url)) ? text(url) : null,
        },
      ]
    }),
  }
}

export type RecentClaim = {
  analysisId: string
  claim: string
  matchId: string
  selection: Selection
  finding: Finding
  at: string
}

const MAX_RECENT = 5
const key = (subject: string) => `odie.claims.${subject}`

/** The API does not list claims, so this browser remembers the latest ones of each user. */
export function loadRecentClaims(subject: string | null): RecentClaim[] {
  if (!subject) return []
  try {
    const stored: unknown = JSON.parse(localStorage.getItem(key(subject)) ?? '[]')
    return Array.isArray(stored) ? (stored as RecentClaim[]) : []
  } catch {
    return []
  }
}

export function saveRecentClaim(subject: string | null, claim: RecentClaim): RecentClaim[] {
  const others = loadRecentClaims(subject).filter((one) => one.analysisId !== claim.analysisId)
  const claims = [claim, ...others].slice(0, MAX_RECENT)
  if (subject) {
    try {
      localStorage.setItem(key(subject), JSON.stringify(claims))
    } catch {
      // Full or blocked storage. The list then only lasts until the page is closed.
    }
  }
  return claims
}
