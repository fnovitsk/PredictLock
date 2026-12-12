import { useEffect, useState } from 'react'
import { objectiveAssetUrl, type ObjectiveAsset } from '../api'
import { NEUTRAL } from '../charts/chartTheme'
import { tintImage } from '../charts/tintImage'
import { TEAM_COLORS } from '../teams'

export type TintedKind = 'guardians' | 'walkers' | 'mid_boss'

export type ObjectiveIcons = Record<TintedKind, Record<string, string>>

const TINTED_ASSETS: Record<TintedKind, ObjectiveAsset> = {
  guardians: 'guardian',
  walkers: 'walker',
  mid_boss: 'mid_boss',
}

const TINT_COLORS = [...Object.values(TEAM_COLORS), NEUTRAL]

export function useObjectiveIcons(): ObjectiveIcons | null {
  const [icons, setIcons] = useState<ObjectiveIcons | null>(null)
  useEffect(() => {
    let active = true
    loadObjectiveIcons()
      .then((loaded) => {
        if (active) {
          setIcons(loaded)
        }
      })
      .catch(() => undefined)
    return () => {
      active = false
    }
  }, [])
  return icons
}

async function loadObjectiveIcons(): Promise<ObjectiveIcons> {
  const entries = await Promise.all(
    Object.entries(TINTED_ASSETS).map(async ([kind, asset]) => [kind, await tintedColors(asset)]),
  )
  return Object.fromEntries(entries) as ObjectiveIcons
}

async function tintedColors(asset: ObjectiveAsset): Promise<Record<string, string>> {
  const url = objectiveAssetUrl(asset)
  const tinted = await Promise.all(TINT_COLORS.map((color) => tintImage(url, color)))
  return Object.fromEntries(TINT_COLORS.map((color, index) => [color, tinted[index] ?? '']))
}
