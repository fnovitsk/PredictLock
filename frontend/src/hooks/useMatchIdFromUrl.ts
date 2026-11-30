import { useCallback, useEffect, useState } from 'react'

const PARAMETER = 'match'

export function parseMatchId(text: string): number | null {
  const trimmed = text.trim()
  if (!/^\d+$/.test(trimmed)) {
    return null
  }
  const value = Number(trimmed)
  return Number.isSafeInteger(value) && value > 0 ? value : null
}

export function useMatchIdFromUrl(): [number | null, (matchId: number) => void] {
  const [matchId, setMatchIdState] = useState(readMatchId)

  useEffect(() => {
    const onPopState = () => {
      setMatchIdState(readMatchId())
    }
    window.addEventListener('popstate', onPopState)
    return () => {
      window.removeEventListener('popstate', onPopState)
    }
  }, [])

  const setMatchId = useCallback((next: number) => {
    const url = new URL(window.location.href)
    url.searchParams.set(PARAMETER, String(next))
    window.history.pushState(null, '', url)
    setMatchIdState(next)
  }, [])

  return [matchId, setMatchId]
}

function readMatchId(): number | null {
  return parseMatchId(new URLSearchParams(window.location.search).get(PARAMETER) ?? '')
}
