import type { MidBossMarker, ObjectiveMarker, Timeline } from './api'
import { TEAM_NAMES, type Team } from './teams'

const TIER_NAMES: Record<string, string> = {
  guardians: 'Guardian',
  walkers: 'Walker',
  base_guardians: 'Base Guardian',
  shrines: 'Shrine',
  patron_phase_1: 'Patron (first phase)',
  patron: 'Patron',
}

const NEARBY_S = 5

export interface ChartMarker {
  time_s: number
  team: Team | null
  text: string
}

export function chartMarkers(timeline: Pick<Timeline, 'objectives' | 'mid_boss'>): ChartMarker[] {
  return [
    ...timeline.objectives.map(objectiveMarker),
    ...timeline.mid_boss.map(midBossMarker),
  ].sort((first, second) => first.time_s - second.time_s)
}

export function markersNear(markers: ChartMarker[], time_s: number): ChartMarker[] {
  return markers.filter((marker) => Math.abs(marker.time_s - time_s) <= NEARBY_S)
}

function objectiveMarker(objective: ObjectiveMarker): ChartMarker {
  const name =
    objective.tier === null
      ? objective.objective
      : (TIER_NAMES[objective.tier] ?? objective.objective)
  return {
    time_s: objective.time_s,
    team: objective.destroyer_team,
    text: `${TEAM_NAMES[objective.destroyer_team]} destroyed a ${name}`,
  }
}

function midBossMarker(midBoss: MidBossMarker): ChartMarker {
  const claimer = midBoss.team_claimed
  const stolen = claimer !== null && midBoss.team_killed !== null && claimer !== midBoss.team_killed
  return {
    time_s: midBoss.time_s,
    team: claimer,
    text:
      claimer === null
        ? 'Mid Boss killed, unclaimed'
        : `${TEAM_NAMES[claimer]} ${stolen ? 'stole' : 'claimed'} the Mid Boss`,
  }
}
