import type { Player } from './api'

const PLAYER_PALETTE = [
  '#58D86A',
  '#8C83FF',
  '#F25CE0',
  '#FF5A5F',
  '#FFD23F',
  '#3FCBFF',
  '#FF9A3C',
  '#C3A6FF',
  '#38E8B0',
  '#FF8FB1',
  '#C6EE4A',
  '#5C9DFF',
]

export type PlayerColors = ReadonlyMap<number, string>

export function playerColors(players: Player[]): PlayerColors {
  return new Map(
    players.map((player, index) => [
      player.slot,
      PLAYER_PALETTE[index % PLAYER_PALETTE.length] ?? '#ffffff',
    ]),
  )
}
