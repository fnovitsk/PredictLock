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

export interface Player {
  slot: number
  team: Team
  hero_id: number
  kills: number
  deaths: number
  assists: number
  net_worth: number
  level: number
  name?: string | null
}

export interface PlayerName {
  slot: number
  name: string
}

export interface Kill {
  time_s: number
  victim_slot: number
  killer_slot: number
}

export interface Swing {
  start_s: number
  end_s: number
  p_start: number
  p_end: number
  kills: Record<Team, number>
  objectives: ObjectiveMarker[]
  mid_boss: MidBossMarker[]
}

export const SERIES_STATS = [
  'net_worth',
  'kills',
  'deaths',
  'assists',
  'level',
  'player_damage',
  'player_healing',
  'last_hits',
  'denies',
  'objective_damage',
] as const

export type SeriesStat = (typeof SERIES_STATS)[number]

export type PlayerSeries = { slot: number } & Record<SeriesStat, number[]>

export interface Hero {
  id: number
  name: string
  color: string | null
  abilities: number[]
}

export type ItemKind = 'upgrade' | 'ability'

export interface Item {
  id: number
  name: string
  kind: ItemKind
  slot: string | null
  tier: number | null
  cost: number | null
}

export interface ItemEvent {
  slot: number
  item_id: number
  time_s: number
  sold_s: number | null
  consumed: boolean
  level: number
}

export interface Timeline {
  match_id: number
  start_time: string
  duration_s: number
  winning_team: Team | null
  leaver_count: number
  model_version: string
  snapshot_times: number[]
  players: Player[]
  kills: Kill[]
  series_times: number[]
  player_series: PlayerSeries[]
  item_events: ItemEvent[]
  points: TimelinePoint[]
  objectives: ObjectiveMarker[]
  mid_boss: MidBossMarker[]
  swings: Swing[]
}

export type MatchSeries = Pick<
  Timeline,
  'players' | 'kills' | 'series_times' | 'player_series' | 'item_events' | 'swings'
>

export interface DashboardData
  extends
    MatchSeries,
    Pick<Timeline, 'duration_s' | 'winning_team' | 'points' | 'objectives' | 'mid_boss'> {
  gapAfterS?: number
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

export interface LiveMessage extends MatchSeries {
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

export type ObjectiveAsset = 'guardian' | 'walker' | 'mid_boss' | `patron_${Team}`

export function objectiveAssetUrl(asset: ObjectiveAsset): string {
  return `/api/assets/objectives/${asset}`
}

export function heroPortraitUrl(heroId: number): string {
  return `/api/assets/heroes/${String(heroId)}/portrait`
}

export function fetchHeroes(signal?: AbortSignal): Promise<Hero[]> {
  return getJson<Hero[]>('/api/heroes', signal)
}

const ITEM_ART_VERSION = 'shop'

export function fetchPlayerNames(matchId: number, signal?: AbortSignal): Promise<PlayerName[]> {
  return getJson<PlayerName[]>(`/api/matches/${String(matchId)}/names`, signal)
}

export function itemImageUrl(itemId: number): string {
  return `/api/assets/items/${String(itemId)}?art=${ITEM_ART_VERSION}`
}

export function fetchItems(signal?: AbortSignal): Promise<Item[]> {
  return getJson<Item[]>('/api/items', signal)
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
