import { useMemo, useState } from 'react'
import type { DashboardData } from '../api'
import { EChart } from '../charts/EChart'
import {
  PLAYER_STATS,
  playerStatsOption,
  type PlayerLine,
  type PlayerStat,
} from '../charts/playerStatsOption'
import { CHART_GROUP } from '../charts/timeAxis'
import type { HeroesById } from '../hooks/useHeroes'
import type { PlayerToggles } from '../hooks/usePlayerToggles'
import type { PlayerColors } from '../playerColors'
import { TEAM_NAMES, Team } from '../teams'
import { ToggleGroup } from './ToggleGroup'

type ShowPreset = 'all' | Team | 'none'

const SHOW_PRESETS: { value: ShowPreset; label: string }[] = [
  { value: 'all', label: 'All' },
  { value: Team.HiddenKing, label: TEAM_NAMES[Team.HiddenKing] },
  { value: Team.Archmother, label: TEAM_NAMES[Team.Archmother] },
  { value: 'none', label: 'None' },
]

interface PlayerStatsChartProps {
  timeline: DashboardData
  heroes: HeroesById
  colors: PlayerColors
  toggles: PlayerToggles
}

export function PlayerStatsChart({ timeline, heroes, colors, toggles }: PlayerStatsChartProps) {
  const [stat, setStat] = useState<PlayerStat>('net_worth')
  const lines = useMemo(
    () => visibleLines(timeline, heroes, colors, toggles.hidden),
    [timeline, heroes, colors, toggles.hidden],
  )
  const option = useMemo(
    () => playerStatsOption(timeline.duration_s, timeline.series_times, lines, stat),
    [timeline, lines, stat],
  )
  const presetHidden = (preset: ShowPreset) => hiddenFor(timeline, preset)
  return (
    <>
      <div className="toggle-bar">
        <ToggleGroup
          label="Stat"
          options={PLAYER_STATS}
          isOn={(value) => value === stat}
          onToggle={setStat}
        />
        <ToggleGroup
          label="Show"
          options={SHOW_PRESETS}
          isOn={(preset) => sameSlots(presetHidden(preset), toggles.hidden)}
          onToggle={(preset) => {
            toggles.setHidden(presetHidden(preset))
          }}
        />
      </div>
      <section className="chart-panel">
        <div className="chart-title">
          Player stats: {PLAYER_STATS.find((option) => option.value === stat)?.label}
          <span className="legend">
            <span className="muted">Click a portrait in the header to hide or show a player</span>
          </span>
        </div>
        <EChart option={option} className="chart" height={340} group={CHART_GROUP} />
      </section>
    </>
  )
}

function visibleLines(
  timeline: DashboardData,
  heroes: HeroesById,
  colors: PlayerColors,
  hidden: ReadonlySet<number>,
): PlayerLine[] {
  return timeline.players.flatMap((player) => {
    const series = timeline.player_series.find((candidate) => candidate.slot === player.slot)
    if (series === undefined || hidden.has(player.slot)) {
      return []
    }
    return [
      {
        series,
        name: heroes.get(player.hero_id)?.name ?? `Hero ${String(player.hero_id)}`,
        color: colors.get(player.slot) ?? '#ffffff',
      },
    ]
  })
}

function hiddenFor(timeline: DashboardData, preset: ShowPreset): ReadonlySet<number> {
  return new Set(
    timeline.players
      .filter((player) => preset === 'none' || (preset !== 'all' && player.team !== preset))
      .map((player) => player.slot),
  )
}

function sameSlots(first: ReadonlySet<number>, second: ReadonlySet<number>): boolean {
  return first.size === second.size && [...first].every((slot) => second.has(slot))
}
