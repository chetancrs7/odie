/**
 * The API's requests and responses, as in backend/app/api/v1/schemas.py.
 *
 * Names that end in `_iso` are timestamps in UTC. Odds are strings with 3 decimals. `ev_pct` and
 * `movement_pct` are in percent, but `threshold_pct` and `max_exposure_pct` are fractions.
 */

// --- Shared ---
export type Verdict = 'VALUE' | 'TRAP_PASS' | 'WAIT' | 'NO_SIGNAL'
export type Selection =
  '1x2_home' | '1x2_draw' | '1x2_away' | 'ou25_over' | 'ou25_under' | 'btts_yes' | 'btts_no'
export type Market = Selection
export type MarketGroup = '1x2' | 'ou25' | 'btts'
export type DepthMode = 'quick' | 'deep'
export type RiskAppetite = 'conservative' | 'balanced' | 'aggressive'
export type BankrollBand = 'small' | 'medium' | 'large'

// --- Health ---
export type HealthResponse = { status: string; env?: string }
export type ReadyzResponse = { status: string; db?: string }

// --- Auth ---
export type GuestTokenResponse = {
  access_token: string
  token_type: 'Bearer'
  /** Seconds */
  expires_in: number
  subject: string
}
export type MeResponse = {
  subject: string
  is_guest: boolean
  roles: string[]
  token_type: string
  /** Seconds since 1970 */
  expires_at: number | null
}

// --- Matches and odds ---
export type MarketOddsSummary = {
  best_price: string
  best_bookmaker: string
  opening_price: string
  movement_pct: number
  n_ticks: number
}
export type MatchListItem = {
  id: string
  external_id: string
  league: string
  home_team: string
  away_team: string
  kickoff_iso: string
  status: string
  created_at_iso: string
  updated_at_iso: string
  /** Only has the markets with odds */
  odds_summary: Partial<Record<Market, MarketOddsSummary>>
}
export type MatchListResponse = { items: MatchListItem[]; total: number }
export type MatchDetailOut = MatchListItem & {
  /** Latest price per market and bookmaker */
  markets_prices: Partial<Record<Market, Record<string, string>>>
}
export type OddsTickOut = {
  market: Market
  bookmaker: string
  price: string
  timestamp_iso: string
  is_opening: boolean
  is_closing: boolean
}
export type TickSummary = {
  opening_price: number | null
  current_price: number | null
  min_price: number | null
  max_price: number | null
  movement_pct: number | null
  direction: 'up' | 'down' | 'flat'
  n_ticks: number
}
export type OddsHistoryResponse = {
  match_id: string
  market: Market | null
  market_group: MarketGroup | null
  markets: Market[]
  bookmaker: string | null
  ticks: OddsTickOut[]
  /** Only has prices if all ticks are of one market */
  summary: TickSummary
  summaries: Partial<Record<Market, TickSummary>>
  bookmakers: string[]
}

// --- Board ---
export type BoardMatchInfo = {
  id: string
  league: string
  home_team: string
  away_team: string
  kickoff_iso: string
  status: string
}
export type BoardLatestAnalysis = {
  analysis_id: string
  selection: Selection
  verdict: Verdict
  confidence: number | null
  ev_pct: number | null
  share_token: string | null
  created_at_iso: string
  /** Sample data, not a real analysis */
  is_placeholder: boolean
}
export type BoardItem = {
  match: BoardMatchInfo
  has_analysis: boolean
  latest_analysis: BoardLatestAnalysis | null
}
export type BoardResponse = { items: BoardItem[] }

// --- Reports ---
export type NodeTraceEntry = {
  node: string
  started_at?: string
  duration_ms?: number
  status: 'ok' | 'error' | 'skipped'
  summary: string
}
export type Citation = {
  kind: 'news' | 'related_news' | 'precedent' | 'claim_news'
  index?: number | string
  source?: string
  title?: string
  url?: string | null
  published_at?: string | null
  summary?: string
  movement_type?: string
  league?: string | null
  similarity?: number
}
export type FinalReport = {
  verdict: Verdict
  confidence: number
  ev_pct: number
  summary: string
  narrative: string
  bull_case: string[]
  bear_case: string[]
  risk_notes: string[]
  citations: Citation[]
}
export type ReportMeta = {
  trace?: NodeTraceEntry[]
  errors?: string[]
  movement?: Record<string, unknown> | null
  quant_baseline?: Record<string, unknown> | null
  risk_assessment?: Record<string, unknown> | null
  portfolio_assessment?: Record<string, unknown> | null
  claim_analysis?: Record<string, unknown> | null
  citation_objects?: Citation[]
  usage?: Record<string, unknown> | null
  depth_mode?: DepthMode
  guardrail_flags?: string[]
  latency_ms?: number | null
  is_placeholder?: boolean
  user_estimate?: number | null
}
/** Partial, because old and sample analyses lack some fields. */
export type ReportJson = Partial<FinalReport> & { meta?: ReportMeta; [key: string]: unknown }

// --- Analyze ---
export type BetLeg = { selection: string; [key: string]: unknown }
export type BetContextIn = {
  /** Above 1 */
  user_odds: number
  stake?: number | null
  bet_type?: 'single' | 'multi'
  /** At most 5 */
  legs?: BetLeg[] | null
}
type AnalyzeTarget = { match_id: string; selection: Selection }
/** The API rejects a quick analysis that comes with a bet, a claim or an estimate. */
export type AnalyzeRequest =
  | (AnalyzeTarget & {
      depth_mode: 'quick'
      bet_context?: null
      user_claim?: null
      user_estimate?: null
    })
  | (AnalyzeTarget & {
      depth_mode?: 'deep'
      bet_context?: BetContextIn | null
      /** At most 500 characters */
      user_claim?: string | null
      /** Between 0 and 1 */
      user_estimate?: number | null
    })
/** The report has no `meta` here. Only saved analyses have it. */
export type AnalyzeResponse = {
  analysis_id: string
  share_token: string
  verdict: Verdict
  confidence: number
  ev_pct: number
  report: ReportJson
  trace: NodeTraceEntry[]
  errors: string[]
}
export type AnalyzeStreamEvent =
  | {
      event: 'started'
      data: {
        analysis_id: string
        match_id: string
        selection: Selection
        depth_mode: DepthMode
      }
    }
  | { event: 'node_started'; data: { node: string; label: string } }
  | {
      event: 'node_completed'
      data: {
        node: string
        duration_ms: number
        status: NodeTraceEntry['status']
        summary: string
      }
    }
  | { event: 'token'; data: { text: string } }
  | { event: 'final'; data: AnalyzeResponse }
  | { event: 'error'; data: { message: string; retryable: boolean } }

// --- Saved analyses ---
export type AnalysisSummary = {
  id: string
  match_id: string
  match_label: string
  league: string
  selection: Selection
  depth_mode: DepthMode
  verdict: Verdict
  confidence: number | null
  ev_pct: number | null
  share_token: string | null
  created_at_iso: string
}
export type AnalysisOut = AnalysisSummary & {
  report: ReportJson
  latency_ms: number | null
  errors: string[]
  is_placeholder: boolean
}
export type AnalysisListResponse = { items: AnalysisSummary[]; total: number }
export type ShareResponse = { share_token: string; share_path: string }

// --- Profile ---
export type UserProfileIn = {
  risk_appetite?: RiskAppetite
  bankroll_band?: BankrollBand | null
  /** 0.005 to 0.1 */
  max_exposure_pct?: number
  /** At most 10, with up to 64 characters each */
  books?: string[]
  leagues?: string[]
  depth_default?: DepthMode
}
export type UserProfileOut = {
  user_id: string
  risk_appetite: RiskAppetite
  bankroll_band: BankrollBand | null
  max_exposure_pct: number
  books: string[]
  leagues: string[]
  depth_default: DepthMode
  /** Null if the profile was never saved */
  created_at_iso: string | null
  updated_at_iso: string | null
}

// --- Watchlist ---
export type WatchlistItemIn = {
  match_id: string
  market: Market
  /** 0.005 to 0.5 */
  threshold_pct?: number
  alert_on_verdict?: boolean
}
export type WatchlistItemUpdate = { threshold_pct?: number; alert_on_verdict?: boolean }
export type WatchlistItemOut = {
  id: number
  match_id: string
  match_label: string
  league: string
  kickoff_iso: string
  market: Market
  threshold_pct: number
  alert_on_verdict: boolean
  last_notified_at_iso: string | null
  current_best_odds: string | null
  opening_price: string | null
  movement_pct: number | null
  latest_verdict: Verdict | null
  latest_confidence: number | null
  latest_ev_pct: number | null
  latest_analysis_id: string | null
  latest_share_token: string | null
  latest_analysis_at_iso: string | null
  created_at_iso: string
}
export type WatchlistListResponse = {
  items: WatchlistItemOut[]
  total: number
  unread_notifications: number
}

// --- Notifications ---
type NotificationPayloadBase = {
  watchlist_id: number
  match_id: string
  match_label: string
  league: string
  market: Market
  analysis_id: string | null
  share_token: string | null
}
export type NotificationPayloadVerdictChange = NotificationPayloadBase & {
  prev_verdict: Verdict | null
  new_verdict: Verdict
  confidence: number | null
  ev_pct: number | null
}
export type NotificationPayloadWatchlistMove = NotificationPayloadBase & {
  movement_pct: number
  threshold_pct: number
  opening_price: string
  current_price: string
}
export type NotificationOut = { id: number; read: boolean; created_at_iso: string } & (
  | { type: 'verdict_change'; payload: NotificationPayloadVerdictChange }
  | { type: 'watchlist_move'; payload: NotificationPayloadWatchlistMove }
)
export type NotificationListResponse = {
  items: NotificationOut[]
  total: number
  unread_count: number
}
export type ReadAllResponse = { updated: number }

// --- Feedback ---
/** Needs at least one of the three. */
export type FeedbackIn = {
  useful?: boolean | null
  verdict_right?: boolean | null
  /** At most 500 characters */
  note?: string | null
}
export type FeedbackOut = {
  id: number
  analysis_id: string
  user_id: string | null
  useful: boolean | null
  verdict_right: boolean | null
  note: string | null
  created_at_iso: string
}
export type FeedbackGetResponse = { feedback: FeedbackOut | null }

// --- Calibration and reliability ---
export type CalibrationBucket = {
  /** Such as "0.7-0.8" */
  bucket: string
  count: number
  mean_estimate: number | null
  actual_win_rate: number | null
  gap: number | null
}
export type CalibrationEstimates = {
  total: number
  settled: number
  pending: number
  unmapped: number
  brier_score: number | null
  buckets: CalibrationBucket[]
}
export type CalibrationFeedbackSummary = {
  total: number
  useful_true: number
  useful_false: number
  verdict_right_true: number
  verdict_right_false: number
}
export type CalibrationResponse = {
  user_id: string
  estimates: CalibrationEstimates
  feedback: CalibrationFeedbackSummary
}
export type ReliabilityGroup = {
  key: string
  total: number
  verdict_right_true: number
  verdict_right_false: number
  accuracy: number | null
}
export type ReliabilityResponse = { group_by: 'league' | 'market'; groups: ReliabilityGroup[] }
