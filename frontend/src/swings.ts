import type { Swing } from './api'
import { formatKills } from './format'
import { objectiveName } from './markers'
import { TEAM_NAMES, Team, opponent } from './teams'

export interface SwingSummary {
  start_s: number
  end_s: number
  team: Team
  points: number
  cause: string
}

export function summarizeSwing(swing: Swing): SwingSummary {
  const team = swing.p_end >= swing.p_start ? Team.HiddenKing : Team.Archmother
  return {
    start_s: swing.start_s,
    end_s: swing.end_s,
    team,
    points: Math.round(Math.abs(swing.p_end - swing.p_start) * 100),
    cause: swingCause(swing, team),
  }
}

export function swingAt(swings: SwingSummary[], time_s: number): number | null {
  const index = swings.findIndex((swing) => swing.start_s <= time_s && time_s <= swing.end_s)
  return index === -1 ? null : index
}

function swingCause(swing: Swing, team: Team): string {
  const parts = [...teamEvents(swing, team), ...teamEvents(swing, opponent(team))]
  return parts.length === 0 ? 'No kills or objectives in this window' : parts.join(', ')
}

function teamEvents(swing: Swing, team: Team): string[] {
  const name = TEAM_NAMES[team]
  const objectives = swing.objectives
    .filter((objective) => objective.destroyer_team === team)
    .map((objective) => `${name} took a ${objectiveName(objective)}`)
  const bosses = swing.mid_boss
    .filter((boss) => boss.team_claimed === team)
    .map(() => `${name} claimed the Mid Boss`)
  const kills = swing.kills[team]
  const killText = kills === 0 ? [] : [`${name} got ${formatKills(kills)}`]
  return [...objectives, ...bosses, ...killText]
}
