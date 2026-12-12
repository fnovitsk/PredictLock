import type { Kill, Player } from '../api'
import type { HeroesById } from '../hooks/useHeroes'
import type { KillIcons } from '../hooks/useKillIcons'
import { TEAM_COLORS, Team, opponent } from '../teams'
import { BASELINE_COLOR, CHART_BACKGROUND } from './chartTheme'

export const KILL_ICON_SIZE = 18
export const LANE_HEIGHT = 20

const MAX_LANES = 4
const ICON_GAP_PX = 2
const ESTIMATED_PLOT_WIDTH_PX = 880
const NEARBY_S = 5

export interface KillStripData {
  kills: Kill[]
  players: Player[]
  heroes: HeroesById
  icons: KillIcons | null
}

interface PlacedKill {
  kill: Kill
  team: Team
  lane: number
}

export interface KillStripLayout {
  placed: PlacedKill[]
  lanes: Record<Team, number>
  height: number
}

export function killStripLayout(strip: KillStripData, duration_s: number): KillStripLayout {
  const teams = teamsBySlot(strip.players)
  const minGapS = ((KILL_ICON_SIZE + ICON_GAP_PX) * duration_s) / ESTIMATED_PLOT_WIDTH_PX
  const laneEnds: Record<Team, number[]> = { hidden_king: [], archmother: [] }
  const placed: PlacedKill[] = []
  for (const kill of strip.kills) {
    const victimTeam = teams.get(kill.victim_slot)
    if (victimTeam === undefined) {
      continue
    }
    const team = opponent(victimTeam)
    const lane = freeLane(laneEnds[team], kill.time_s, minGapS)
    laneEnds[team][lane] = kill.time_s
    placed.push({ kill, team, lane })
  }
  const lanes = {
    hidden_king: Math.max(1, laneEnds.hidden_king.length),
    archmother: Math.max(1, laneEnds.archmother.length),
  }
  return { placed, lanes, height: (lanes.hidden_king + lanes.archmother) * LANE_HEIGHT }
}

export function killStripSeries(strip: KillStripData, layout: KillStripLayout) {
  return {
    type: 'scatter',
    xAxisIndex: 1,
    yAxisIndex: 1,
    silent: true,
    data: layout.placed.map(({ kill, team, lane }) => ({
      value: [kill.time_s, team === Team.HiddenKing ? lane + 0.5 : -(lane + 0.5)],
      symbol: iconFor(strip, kill),
      symbolSize: KILL_ICON_SIZE,
      itemStyle: {
        color: TEAM_COLORS[opponent(team)],
        borderColor: CHART_BACKGROUND,
        borderWidth: 1,
      },
    })),
    markLine: {
      silent: true,
      symbol: 'none',
      label: { show: false },
      data: [{ yAxis: 0, lineStyle: { color: BASELINE_COLOR, type: 'solid', width: 1 } }],
    },
  }
}

export interface NearbyKill {
  time_s: number
  killerTeam: Team | null
  killer: KillHero | null
  victim: KillHero | null
}

export interface KillHero {
  heroId: number
  name: string
}

export function killsNear(strip: KillStripData, time_s: number): NearbyKill[] {
  const teams = teamsBySlot(strip.players)
  return strip.kills
    .filter((kill) => Math.abs(kill.time_s - time_s) <= NEARBY_S)
    .map((kill) => ({
      time_s: kill.time_s,
      killerTeam: teams.get(kill.killer_slot) ?? null,
      killer: killHero(strip, kill.killer_slot),
      victim: killHero(strip, kill.victim_slot),
    }))
}

function freeLane(laneEnds: number[], time_s: number, minGapS: number): number {
  const free = laneEnds.findIndex((end) => time_s - end >= minGapS)
  if (free !== -1) {
    return free
  }
  if (laneEnds.length < MAX_LANES) {
    return laneEnds.length
  }
  return laneEnds.indexOf(Math.min(...laneEnds))
}

function iconFor(strip: KillStripData, kill: Kill): string {
  const icon = strip.icons?.get(kill.victim_slot)
  return icon === undefined ? 'circle' : `image://${icon}`
}

function killHero(strip: KillStripData, slot: number): KillHero | null {
  const player = strip.players.find((candidate) => candidate.slot === slot)
  if (player === undefined) {
    return null
  }
  return {
    heroId: player.hero_id,
    name: strip.heroes.get(player.hero_id)?.name ?? `Hero ${String(player.hero_id)}`,
  }
}

function teamsBySlot(players: Player[]): Map<number, Team> {
  return new Map(players.map((player) => [player.slot, player.team]))
}
