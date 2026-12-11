import type { Team } from './teams'

export interface TimelinePoint {
  time_s: number
  p_hidden_king_win: number
}

export interface ObjectiveMarker {
  time_s: number
  objective: string
  tier: string | null
  destroyer_team: Team
}

export interface MidBossMarker {
  time_s: number
  team_killed: Team | null
  team_claimed: Team | null
}

export interface Timeline {
  match_id: number
  start_time: string
  duration_s: number
  winning_team: Team | null
  leaver_count: number
  model_version: string
  snapshot_times: number[]
  points: TimelinePoint[]
  objectives: ObjectiveMarker[]
  mid_boss: MidBossMarker[]
}

export type LiveStatus =
  'connecting' | 'waiting_for_relay' | 'live' | 'reconnecting' | 'ended' | 'failed'

export interface ErrorDetail {
  error: string
  message: string
}

export interface LiveCheck {
  match_id: number
  status: LiveStatus
}

export interface LiveMessage {
  type: 'snapshot' | 'update'
  match_id: number
  model_version: string
  status: LiveStatus
  failure: ErrorDetail | null
  winning_team: Team | null
  last_data_at: string | null
  points: TimelinePoint[]
  objectives: ObjectiveMarker[]
  mid_boss: MidBossMarker[]
}

export interface LiveErrorMessage extends ErrorDetail {
  type: 'error'
}

export interface ModelInfo {
  version: string
  kind: string
  created_at: string
  test_scores: {
    log_loss: number
    brier: number
    accuracy: number
    matches: number
  }
}

export type ApiErrorCode =
  | 'not_available'
  | 'not_live'
  | 'not_standard'
  | 'rate_limited'
  | 'no_model'
  | 'upstream'
  | 'invalid'
  | 'unknown'

export class ApiError extends Error {
  readonly status: number
  readonly code: ApiErrorCode

  constructor(status: number, code: ApiErrorCode, message: string) {
    super(message)
    this.status = status
    this.code = code
  }
}

const KNOWN_CODES = new Set<string>([
  'not_available',
  'not_live',
  'not_standard',
  'rate_limited',
  'no_model',
  'upstream',
])

export function fetchTimeline(matchId: number, signal?: AbortSignal): Promise<Timeline> {
  return getJson<Timeline>(`/api/matches/${String(matchId)}/timeline`, signal)
}

export function fetchLiveCheck(matchId: number, signal?: AbortSignal): Promise<LiveCheck> {
  return getJson<LiveCheck>(`/api/matches/${String(matchId)}/live`, signal)
}

export function liveSocketUrl(matchId: number): string {
  const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
  return `${protocol}//${window.location.host}/api/live/${String(matchId)}`
}

export function errorFromDetail(detail: ErrorDetail, status = 0): ApiError {
  const code = KNOWN_CODES.has(detail.error) ? (detail.error as ApiErrorCode) : 'unknown'
  return new ApiError(status, code, detail.message)
}

export function fetchModel(signal?: AbortSignal): Promise<ModelInfo> {
  return getJson<ModelInfo>('/api/model', signal)
}

async function getJson<T>(path: string, signal?: AbortSignal): Promise<T> {
  const response = await fetch(path, { signal })
  if (response.ok) {
    return (await response.json()) as T
  }
  throw await apiError(response)
}

async function apiError(response: Response): Promise<ApiError> {
  const body = (await response.json().catch(() => null)) as { detail?: unknown } | null
  const detail = body?.detail
  if (Array.isArray(detail)) {
    return new ApiError(response.status, 'invalid', 'That is not a valid match ID.')
  }
  if (isErrorDetail(detail) && KNOWN_CODES.has(detail.error)) {
    return errorFromDetail(detail, response.status)
  }
  return new ApiError(
    response.status,
    'unknown',
    `The server answered ${String(response.status)}. Is the backend running?`,
  )
}

function isErrorDetail(value: unknown): value is ErrorDetail {
  return (
    typeof value === 'object' &&
    value !== null &&
    typeof (value as { error?: unknown }).error === 'string' &&
    typeof (value as { message?: unknown }).message === 'string'
  )
}
