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
  'not_available' | 'not_standard' | 'no_model' | 'upstream' | 'invalid' | 'unknown'

export class ApiError extends Error {
  readonly status: number
  readonly code: ApiErrorCode

  constructor(status: number, code: ApiErrorCode, message: string) {
    super(message)
    this.status = status
    this.code = code
  }
}

const KNOWN_CODES = new Set<string>(['not_available', 'not_standard', 'no_model', 'upstream'])

export function fetchTimeline(matchId: number, signal?: AbortSignal): Promise<Timeline> {
  return getJson<Timeline>(`/api/matches/${String(matchId)}/timeline`, signal)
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
    return new ApiError(response.status, detail.error as ApiErrorCode, detail.message)
  }
  return new ApiError(
    response.status,
    'unknown',
    `The server answered ${String(response.status)}. Is the backend running?`,
  )
}

function isErrorDetail(value: unknown): value is { error: string; message: string } {
  return (
    typeof value === 'object' &&
    value !== null &&
    typeof (value as { error?: unknown }).error === 'string' &&
    typeof (value as { message?: unknown }).message === 'string'
  )
}
