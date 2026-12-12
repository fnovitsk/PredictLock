import { useMemo } from 'react'
import type { Player } from '../api'
import { EChart } from '../charts/EChart'
import { killStripLayout, type KillStripData } from '../charts/killStrip'
import { CHART_GROUP } from '../charts/timeAxis'
import {
  probabilityChartHeight,
  probabilityOption,
  type ChartData,
} from '../charts/probabilityOption'
import { useKillIcons } from '../hooks/useKillIcons'
import { MARKER_LAYERS, useMarkerToggles, type MarkerLayer } from '../hooks/useMarkerToggles'
import { useObjectiveIcons } from '../hooks/useObjectiveIcons'
import { chartMarkers, type ChartMarker } from '../markers'
import type { SwingSummary } from '../swings'
import { TEAM_COLORS, TEAM_NAMES, Team } from '../teams'
import { ToggleGroup } from './ToggleGroup'

const NO_PLAYERS: Player[] = []
const NO_SWINGS: SwingSummary[] = []

interface ProbabilityChartProps {
  timeline: ChartData
  kills?: Omit<KillStripData, 'icons'>
  swings?: SwingSummary[]
  focusTime?: number | null
  onAxisTime?: (time_s: number | null) => void
}

export function ProbabilityChart({
  timeline,
  kills,
  swings,
  focusTime,
  onAxisTime,
}: ProbabilityChartProps) {
  const icons = useObjectiveIcons()
  const killIcons = useKillIcons(kills?.players ?? NO_PLAYERS)
  const layers = useMarkerToggles()
  const showKills = kills !== undefined && layers.shown.has('kills')
  const strip = useMemo(() => {
    if (kills === undefined || !showKills) {
      return null
    }
    const data = { ...kills, icons: killIcons }
    return { data, layout: killStripLayout(data, timeline.duration_s) }
  }, [kills, showKills, killIcons, timeline.duration_s])
  const shownSwings = swings !== undefined && layers.shown.has('swings') ? swings : NO_SWINGS
  const option = useMemo(
    () =>
      probabilityOption(
        timeline,
        shownMarkers(chartMarkers(timeline), layers.shown),
        icons,
        strip,
        shownSwings,
      ),
    [timeline, layers.shown, icons, strip, shownSwings],
  )
  const options = MARKER_LAYERS.filter(
    (layer) =>
      (layer.value !== 'kills' || kills !== undefined) &&
      (layer.value !== 'swings' || swings !== undefined),
  )
  return (
    <>
      <ToggleGroup
        label="Markers"
        options={options}
        isOn={(layer) => layers.shown.has(layer)}
        onToggle={layers.toggle}
      />
      <section className="chart-panel">
        <div className="chart-title">
          Win probability
          <span className="legend">
            <span style={{ color: TEAM_COLORS[Team.HiddenKing] }}>
              ▲ {TEAM_NAMES[Team.HiddenKing]}
            </span>
            <span style={{ color: TEAM_COLORS[Team.Archmother] }}>
              ▼ {TEAM_NAMES[Team.Archmother]}
            </span>
            <span className="muted">Markers on the taking team's side</span>
          </span>
        </div>
        <EChart
          option={option}
          className="chart"
          height={probabilityChartHeight(strip)}
          group={CHART_GROUP}
          focusTime={focusTime}
          onAxisTime={onAxisTime}
        />
      </section>
    </>
  )
}

function shownMarkers(markers: ChartMarker[], shown: ReadonlySet<MarkerLayer>): ChartMarker[] {
  return markers.filter((marker) =>
    shown.has(marker.kind === 'mid_boss' ? 'mid_boss' : 'objectives'),
  )
}
