import type { Selection } from '@/api/types'

export const PATHS = {
  board: '/dashboard',
  odds: '/odds',
  quick: '/quick',
  deep: '/deep',
  history: '/history',
  shared: '/shared',
  slip: '/bet-slip',
  claim: '/claim',
  watchlist: '/watchlist',
  feedback: '/feedback',
  risk: '/risk-profile',
  calibration: '/calibration',
  howItWorks: '/how-it-works',
  login: '/login',
} as const

type MatchPage = typeof PATHS.board | typeof PATHS.odds | typeof PATHS.quick | typeof PATHS.deep

type Shown = {
  selection?: Selection | null
  /** The ID of a saved analysis */
  analysis?: string | null
  /** Needed to open analyses of someone else, such as those on the board */
  share?: string | null
}

export function withMatch(page: MatchPage, matchId: string, shown: Shown = {}): string {
  const query = new URLSearchParams({ match: matchId })
  for (const [name, value] of Object.entries(shown)) if (value) query.set(name, value)
  return `${page}?${query}`
}

type SavedAnalysis = { id: string; match_id: string; selection: Selection; depth_mode: string }

export function analysisPath({ id, match_id, selection, depth_mode }: SavedAnalysis): string {
  const page = depth_mode === 'quick' ? PATHS.quick : PATHS.deep
  return withMatch(page, match_id, { selection, analysis: id })
}

/** The full address of the public report page */
export function shareUrl(shareToken: string): string {
  return `${window.location.origin}/report/${encodeURIComponent(shareToken)}`
}

/** The main part of every page, for the link that skips the menu */
export const MAIN_ID = 'main-content'
