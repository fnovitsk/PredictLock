import { useEffect, useState } from 'react'
import { ApiError, fetchLiveCheck } from '../api'
import { asApiError } from './useTimeline'

export type LiveCheckState =
  { kind: 'idle' } | { kind: 'checking' } | { kind: 'ended' } | { kind: 'error'; error: ApiError }

type Result = { kind: 'ended' } | { kind: 'error'; error: ApiError }

interface StoredResult {
  matchId: number
  result: Result
}

export function useLiveCheck(
  matchId: number | null,
  onLive: (matchId: number) => void,
): LiveCheckState {
  const [stored, setStored] = useState<StoredResult | null>(null)

  useEffect(() => {
    if (matchId === null) {
      return
    }
    const controller = new AbortController()
    fetchLiveCheck(matchId, controller.signal)
      .then((check) => {
        if (check.status === 'ended') {
          setStored({ matchId, result: { kind: 'ended' } })
        } else {
          onLive(matchId)
        }
      })
      .catch((error: unknown) => {
        if (!controller.signal.aborted) {
          setStored({ matchId, result: { kind: 'error', error: asApiError(error) } })
        }
      })
    return () => {
      controller.abort()
    }
  }, [matchId, onLive])

  if (matchId === null) {
    return { kind: 'idle' }
  }
  if (stored?.matchId !== matchId) {
    return { kind: 'checking' }
  }
  return stored.result
}
