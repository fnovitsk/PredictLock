import { useCallback, useState } from 'react'

export interface PlayerToggles {
  hidden: ReadonlySet<number>
  toggle: (slot: number) => void
  setHidden: (hidden: ReadonlySet<number>) => void
}

export function usePlayerToggles(): PlayerToggles {
  const [hidden, setHidden] = useState<ReadonlySet<number>>(new Set())
  const toggle = useCallback((slot: number) => {
    setHidden((current) => {
      const next = new Set(current)
      if (!next.delete(slot)) {
        next.add(slot)
      }
      return next
    })
  }, [])
  return { hidden, toggle, setHidden }
}
