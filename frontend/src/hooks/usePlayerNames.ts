import { useEffect, useState } from 'react'
import { fetchPlayerNames } from '../api'

export type NamesBySlot = ReadonlyMap<number, string>

export const NO_NAMES: NamesBySlot = new Map()

export function usePlayerNames(matchId: number): NamesBySlot {
  const [names, setNames] = useState<{ matchId: number; names: NamesBySlot } | null>(null)
  useEffect(() => {
    const controller = new AbortController()
    fetchPlayerNames(matchId, controller.signal)
      .then((list) => {
        setNames({ matchId, names: new Map(list.map((player) => [player.slot, player.name])) })
      })
      .catch(() => undefined)
    return () => {
      controller.abort()
    }
  }, [matchId])
  return names?.matchId === matchId ? names.names : NO_NAMES
}
