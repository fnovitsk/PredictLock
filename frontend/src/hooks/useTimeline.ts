import { useEffect, useState } from 'react'
import { ApiError, fetchTimeline, type Timeline } from '../api'

export type TimelineState =
  | { kind: 'idle' }
  | { kind: 'loading' }
  | { kind: 'error'; error: ApiError }
  | { kind: 'ready'; timeline: Timeline }

type Result = { kind: 'error'; error: ApiError } | { kind: 'ready'; timeline: Timeline }

interface StoredResult {
  matchId: number
  result: Result
}

export function useTimeline(matchId: number | null): TimelineState {
  const [stored, setStored] = useState<StoredResult | null>(null)

  useEffect(() => {
    if (matchId === null) {
      return
    }
    const controller = new AbortController()
    fetchTimeline(matchId, controller.signal)
      .then((timeline) => {
        setStored({ matchId, result: { kind: 'ready', timeline } })
      })
      .catch((error: unknown) => {
        if (!controller.signal.aborted) {
          setStored({ matchId, result: { kind: 'error', error: asApiError(error) } })
        }
      })
    return () => {
      controller.abort()
    }
  }, [matchId])

  if (matchId === null) {
    return { kind: 'idle' }
  }
  if (stored?.matchId !== matchId) {
    return { kind: 'loading' }
  }
  return stored.result
}

export function asApiError(error: unknown): ApiError {
  if (error instanceof ApiError) {
    return error
  }
  return new ApiError(0, 'unknown', "Can't reach the backend. Is the server running?")
}
