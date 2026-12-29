import { issueGuestToken } from '@/auth/guest'

import { apiFetch } from './client'
import { streamAnalyze } from './sse'
import type {
  AnalysisListResponse,
  AnalysisOut,
  AnalyzeRequest,
  AnalyzeResponse,
  BoardResponse,
  CalibrationResponse,
  FeedbackGetResponse,
  FeedbackIn,
  FeedbackOut,
  HealthResponse,
  Market,
  MarketGroup,
  MatchDetailOut,
  MatchListResponse,
  MeResponse,
  NotificationListResponse,
  NotificationOut,
  OddsHistoryResponse,
  ReadAllResponse,
  ReadyzResponse,
  ReliabilityResponse,
  ShareResponse,
  UserProfileIn,
  UserProfileOut,
  WatchlistItemIn,
  WatchlistItemOut,
  WatchlistItemUpdate,
  WatchlistListResponse,
} from './types'

const API = '/api/v1'
const id = encodeURIComponent

type Page = { limit?: number; offset?: number }

export const health = {
  check: ({ signal, timeoutMs = 60_000 }: { signal?: AbortSignal; timeoutMs?: number } = {}) =>
    apiFetch<HealthResponse>(`${API}/healthz`, { auth: false, signal, timeoutMs }),
  ready: (signal?: AbortSignal) =>
    apiFetch<ReadyzResponse>(`${API}/readyz`, { auth: false, signal }),
}

export const auth = {
  /** Also stores the token. */
  guestToken: issueGuestToken,
  me: (signal?: AbortSignal) => apiFetch<MeResponse>(`${API}/me`, { signal }),
}

export const matches = {
  list: (
    query: { league?: string; status?: string; from?: string; to?: string } & Page = {},
    signal?: AbortSignal,
  ) => apiFetch<MatchListResponse>(`${API}/matches`, { query, signal }),
  get: (matchId: string, signal?: AbortSignal) =>
    apiFetch<MatchDetailOut>(`${API}/matches/${id(matchId)}`, { signal }),
}

export const odds = {
  /** Takes a market or a group, not both. */
  history: (
    matchId: string,
    query: { market?: Market; market_group?: MarketGroup; bookmaker?: string } = {},
    signal?: AbortSignal,
  ) => apiFetch<OddsHistoryResponse>(`${API}/matches/${id(matchId)}/odds`, { query, signal }),
}

export const board = {
  get: (query: { window_hours?: number; limit?: number } = {}, signal?: AbortSignal) =>
    apiFetch<BoardResponse>(`${API}/board`, { query, signal }),
}

export const analyze = {
  run: (body: AnalyzeRequest, signal?: AbortSignal) =>
    apiFetch<AnalyzeResponse>(`${API}/analyze`, {
      method: 'POST',
      body,
      signal,
      timeoutMs: 120_000,
    }),
  stream: streamAnalyze,
}

export const analyses = {
  list: (query: Page = {}, signal?: AbortSignal) =>
    apiFetch<AnalysisListResponse>(`${API}/analyses`, { query, signal }),
  get: (analysisId: string, query: { share_token?: string } = {}, signal?: AbortSignal) =>
    apiFetch<AnalysisOut>(`${API}/analyses/${id(analysisId)}`, { query, signal }),
  getShare: (shareToken: string, signal?: AbortSignal) =>
    apiFetch<AnalysisOut>(`${API}/analyses/share/${id(shareToken)}`, { auth: false, signal }),
  /** Replaces the share link, so the old one stops working. */
  rotateShare: (analysisId: string) =>
    apiFetch<ShareResponse>(`${API}/analyses/${id(analysisId)}/share`, { method: 'POST' }),
  delete: (analysisId: string) =>
    apiFetch<undefined>(`${API}/analyses/${id(analysisId)}`, { method: 'DELETE' }),
}

export const profile = {
  get: (signal?: AbortSignal) => apiFetch<UserProfileOut>(`${API}/me/profile`, { signal }),
  put: (body: UserProfileIn) =>
    apiFetch<UserProfileOut>(`${API}/me/profile`, { method: 'PUT', body }),
  delete: () => apiFetch<undefined>(`${API}/me/profile`, { method: 'DELETE' }),
}

export const watchlist = {
  list: (signal?: AbortSignal) => apiFetch<WatchlistListResponse>(`${API}/watchlist`, { signal }),
  create: (body: WatchlistItemIn) =>
    apiFetch<WatchlistItemOut>(`${API}/watchlist`, { method: 'POST', body }),
  update: (watchlistId: number, body: WatchlistItemUpdate) =>
    apiFetch<WatchlistItemOut>(`${API}/watchlist/${watchlistId}`, { method: 'PATCH', body }),
  delete: (watchlistId: number) =>
    apiFetch<undefined>(`${API}/watchlist/${watchlistId}`, { method: 'DELETE' }),
}

export const notifications = {
  list: (query: { read?: boolean } & Page = {}, signal?: AbortSignal) =>
    apiFetch<NotificationListResponse>(`${API}/notifications`, { query, signal }),
  markRead: (notificationId: number) =>
    apiFetch<NotificationOut>(`${API}/notifications/${notificationId}/read`, { method: 'POST' }),
  markAllRead: () => apiFetch<ReadAllResponse>(`${API}/notifications/read-all`, { method: 'POST' }),
  delete: (notificationId: number) =>
    apiFetch<undefined>(`${API}/notifications/${notificationId}`, { method: 'DELETE' }),
}

export const feedback = {
  post: (analysisId: string, body: FeedbackIn) =>
    apiFetch<FeedbackOut>(`${API}/analyses/${id(analysisId)}/feedback`, { method: 'POST', body }),
  get: (analysisId: string, signal?: AbortSignal) =>
    apiFetch<FeedbackGetResponse>(`${API}/analyses/${id(analysisId)}/feedback`, { signal }),
  delete: (analysisId: string) =>
    apiFetch<undefined>(`${API}/analyses/${id(analysisId)}/feedback`, { method: 'DELETE' }),
}

export const calibration = {
  get: (signal?: AbortSignal) => apiFetch<CalibrationResponse>(`${API}/me/calibration`, { signal }),
}

export const reliability = {
  get: (groupBy: 'league' | 'market' = 'league', signal?: AbortSignal) =>
    apiFetch<ReliabilityResponse>(`${API}/me/reliability`, {
      query: { group_by: groupBy },
      signal,
    }),
}
