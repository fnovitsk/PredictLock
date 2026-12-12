import { useEffect, useState } from 'react'
import { heroPortraitUrl, type Player } from '../api'
import { ringedPortrait } from '../charts/ringedPortrait'
import { TEAM_COLORS } from '../teams'

export type KillIcons = ReadonlyMap<number, string>

export function useKillIcons(players: Player[]): KillIcons | null {
  const [icons, setIcons] = useState<KillIcons | null>(null)
  useEffect(() => {
    let active = true
    loadKillIcons(players)
      .then((loaded) => {
        if (active) {
          setIcons(loaded)
        }
      })
      .catch(() => undefined)
    return () => {
      active = false
    }
  }, [players])
  return icons
}

async function loadKillIcons(players: Player[]): Promise<KillIcons> {
  const icons = await Promise.all(
    players.map(async (player) => {
      const icon = await ringedPortrait(
        heroPortraitUrl(player.hero_id),
        TEAM_COLORS[player.team],
      ).catch(() => null)
      return [player.slot, icon] as const
    }),
  )
  return new Map(icons.filter((entry): entry is [number, string] => entry[1] !== null))
}
