import { useCallback, useState } from 'react'

export type MarkerLayer = 'objectives' | 'mid_boss' | 'kills' | 'swings'

export const MARKER_LAYERS: { value: MarkerLayer; label: string }[] = [
  { value: 'objectives', label: 'Objectives' },
  { value: 'mid_boss', label: 'Mid Boss' },
  { value: 'kills', label: 'Kills' },
  { value: 'swings', label: 'Swings' },
]

export interface MarkerToggles {
  shown: ReadonlySet<MarkerLayer>
  toggle: (layer: MarkerLayer) => void
}

const ALL_LAYERS: ReadonlySet<MarkerLayer> = new Set(MARKER_LAYERS.map((layer) => layer.value))

export function useMarkerToggles(): MarkerToggles {
  const [shown, setShown] = useState<ReadonlySet<MarkerLayer>>(ALL_LAYERS)
  const toggle = useCallback((layer: MarkerLayer) => {
    setShown((current) => {
      const next = new Set(current)
      if (!next.delete(layer)) {
        next.add(layer)
      }
      return next
    })
  }, [])
  return { shown, toggle }
}
