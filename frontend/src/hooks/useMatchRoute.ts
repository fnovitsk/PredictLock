import { useCallback, useEffect, useState } from 'react'

const REPLAY_PARAMETER = 'match'
const LIVE_PARAMETER = 'live'

export interface MatchRoute {
  matchId: number
  live: boolean
}

export type Navigate = (route: MatchRoute, replace?: boolean) => void

export function parseMatchId(text: string): number | null {
  const trimmed = text.trim()
  if (!/^\d+$/.test(trimmed)) {
    return null
  }
  const value = Number(trimmed)
  return Number.isSafeInteger(value) && value > 0 ? value : null
}

export function useMatchRoute(): [MatchRoute | null, Navigate] {
  const [route, setRoute] = useState(readRoute)

  useEffect(() => {
    const onPopState = () => {
      setRoute(readRoute())
    }
    window.addEventListener('popstate', onPopState)
    return () => {
      window.removeEventListener('popstate', onPopState)
    }
  }, [])

  const navigate = useCallback<Navigate>((next, replace = false) => {
    const url = new URL(window.location.href)
    url.searchParams.delete(REPLAY_PARAMETER)
    url.searchParams.delete(LIVE_PARAMETER)
    url.searchParams.set(next.live ? LIVE_PARAMETER : REPLAY_PARAMETER, String(next.matchId))
    if (replace) {
      window.history.replaceState(null, '', url)
    } else {
      window.history.pushState(null, '', url)
    }
    setRoute(next)
  }, [])

  return [route, navigate]
}

function readRoute(): MatchRoute | null {
  const parameters = new URLSearchParams(window.location.search)
  const liveId = parseMatchId(parameters.get(LIVE_PARAMETER) ?? '')
  if (liveId !== null) {
    return { matchId: liveId, live: true }
  }
  const replayId = parseMatchId(parameters.get(REPLAY_PARAMETER) ?? '')
  return replayId === null ? null : { matchId: replayId, live: false }
}
