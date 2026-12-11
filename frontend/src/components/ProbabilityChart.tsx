import { useMemo } from 'react'
import { EChart } from '../charts/EChart'
import { probabilityOption, type ChartData } from '../charts/probabilityOption'
import { chartMarkers } from '../markers'
import { TEAM_COLORS, TEAM_NAMES, Team } from '../teams'

interface ProbabilityChartProps {
  timeline: ChartData
}

export function ProbabilityChart({ timeline }: ProbabilityChartProps) {
  const option = useMemo(() => probabilityOption(timeline, chartMarkers(timeline)), [timeline])
  return (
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
          <span className="muted">◆ objectives and Mid Boss</span>
        </span>
      </div>
      <EChart option={option} className="chart" />
    </section>
  )
}
