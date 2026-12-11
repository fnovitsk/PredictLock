import { useEffect, useState } from 'react'
import {
  ApiError,
  errorFromDetail,
  liveSocketUrl,
  type LiveErrorMessage,
  type LiveMessage,
  type LiveStatus,
  type MidBossMarker,
  type ObjectiveMarker,
  type TimelinePoint,
} from '../api'
import type { Team } from '../teams'

const RETRY_DELAYS_MS = [1000, 2000, 5000, 10000]
const ATTEMPTS_BEFORE_GIVING_UP = 3

export interface LiveTimeline {
  match_id: number
  model_version: string
  status: LiveStatus
  winning_team: Team | null
  last_data_at: Date | null
  points: TimelinePoint[]
  objectives: ObjectiveMarker[]
  mid_boss: MidBossMarker[]
}

export type LiveState =
  | { kind: 'idle' }
  | { kind: 'connecting' }
  | { kind: 'error'; error: ApiError }
  | { kind: 'live'; live: LiveTimeline; connected: boolean }

interface StoredState {
  matchId: number
  state: LiveState
}

export function useLiveTimeline(matchId: number | null): LiveState {
  const [stored, setStored] = useState<StoredState | null>(null)

  useEffect(() => {
    if (matchId === null) {
      return
    }
    return followLive(matchId, (state) => {
      setStored({ matchId, state })
    })
  }, [matchId])

  if (matchId === null) {
    return { kind: 'idle' }
  }
  if (stored?.matchId !== matchId) {
    return { kind: 'connecting' }
  }
  return stored.state
}

function followLive(matchId: number, publish: (state: LiveState) => void): () => void {
  let socket: WebSocket | null = null
  let retry: number | undefined
  let closed = false
  let finished = false
  let failedAttempts = 0
  let live: LiveTimeline | null = null

  const finish = (error: ApiError) => {
    finished = true
    publish({ kind: 'error', error })
  }

  const receive = (event: MessageEvent<string>) => {
    const message = JSON.parse(event.data) as LiveMessage | LiveErrorMessage
    if (message.type === 'error') {
      finish(errorFromDetail(message))
      return
    }
    if (message.failure !== null) {
      finish(errorFromDetail(message.failure))
      return
    }
    failedAttempts = 0
    live = applyMessage(live, message)
    finished = message.status === 'ended'
    publish({ kind: 'live', live, connected: true })
  }

  const reconnect = () => {
    if (closed || finished) {
      return
    }
    failedAttempts += 1
    if (live === null && failedAttempts >= ATTEMPTS_BEFORE_GIVING_UP) {
      finish(new ApiError(0, 'unknown', "Can't reach the backend. Is the server running?"))
      return
    }
    if (live !== null) {
      publish({ kind: 'live', live, connected: false })
    }
    const delay = RETRY_DELAYS_MS[Math.min(failedAttempts, RETRY_DELAYS_MS.length) - 1]
    retry = window.setTimeout(connect, delay)
  }

  const connect = () => {
    socket = new WebSocket(liveSocketUrl(matchId))
    socket.onmessage = receive
    socket.onclose = reconnect
  }

  connect()
  return () => {
    closed = true
    window.clearTimeout(retry)
    socket?.close()
  }
}

function applyMessage(current: LiveTimeline | null, message: LiveMessage): LiveTimeline {
  const previous = message.type === 'snapshot' || current === null ? [] : current.points
  return {
    match_id: message.match_id,
    model_version: message.model_version,
    status: message.status,
    winning_team: message.winning_team,
    last_data_at: message.last_data_at === null ? null : new Date(message.last_data_at),
    points: mergePoints(previous, message.points),
    objectives: message.objectives,
    mid_boss: message.mid_boss,
  }
}

function mergePoints(existing: TimelinePoint[], incoming: TimelinePoint[]): TimelinePoint[] {
  const first = incoming[0]
  if (first === undefined) {
    return existing
  }
  const last = existing.at(-1)
  if (last === undefined || first.time_s > last.time_s) {
    return [...existing, ...incoming]
  }
  const byTime = new Map(existing.map((point) => [point.time_s, point]))
  for (const point of incoming) {
    byTime.set(point.time_s, point)
  }
  return [...byTime.values()].sort((a, b) => a.time_s - b.time_s)
}
