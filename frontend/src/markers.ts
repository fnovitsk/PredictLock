import type { MidBossMarker, ObjectiveMarker, Timeline } from './api'
import { TEAM_NAMES, type Team } from './teams'

type ObjectiveTier =
  'guardians' | 'walkers' | 'base_guardians' | 'shrines' | 'patron_phase_1' | 'patron'

export type MarkerKind = ObjectiveTier | 'mid_boss' | 'other'

const TIER_NAMES: Record<ObjectiveTier, string> = {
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
  kind: MarkerKind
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

export function objectiveName(objective: ObjectiveMarker): string {
  const tier = objectiveTier(objective.tier)
  return tier === null ? objective.objective : TIER_NAMES[tier]
}

function objectiveMarker(objective: ObjectiveMarker): ChartMarker {
  const tier = objectiveTier(objective.tier)
  const name = objectiveName(objective)
  return {
    time_s: objective.time_s,
    team: objective.destroyer_team,
    kind: tier ?? 'other',
    text: `${TEAM_NAMES[objective.destroyer_team]} destroyed a ${name}`,
  }
}

function objectiveTier(tier: string | null): ObjectiveTier | null {
  return tier !== null && tier in TIER_NAMES ? (tier as ObjectiveTier) : null
}

function midBossMarker(midBoss: MidBossMarker): ChartMarker {
  const claimer = midBoss.team_claimed
  const stolen = claimer !== null && midBoss.team_killed !== null && claimer !== midBoss.team_killed
  return {
    time_s: midBoss.time_s,
    team: claimer,
    kind: 'mid_boss',
    text:
      claimer === null
        ? 'Mid Boss killed, unclaimed'
        : `${TEAM_NAMES[claimer]} ${stolen ? 'stole' : 'claimed'} the Mid Boss`,
  }
}
