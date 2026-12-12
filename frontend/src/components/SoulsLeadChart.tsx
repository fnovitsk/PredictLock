import { useMemo } from 'react'
import { EChart } from '../charts/EChart'
import { soulsLead, soulsLeadOption, type SoulsLeadData } from '../charts/soulsLeadOption'
import { CHART_GROUP } from '../charts/timeAxis'
import { TEAM_COLORS, TEAM_NAMES, Team } from '../teams'

export function SoulsLeadChart({ data }: { data: SoulsLeadData }) {
  const option = useMemo(() => soulsLeadOption(data, soulsLead(data)), [data])
  return (
    <section className="chart-panel">
      <div className="chart-title">
        Souls lead
        <span className="legend">
          <span style={{ color: TEAM_COLORS[Team.HiddenKing] }}>
            ▲ {TEAM_NAMES[Team.HiddenKing]} ahead
          </span>
          <span style={{ color: TEAM_COLORS[Team.Archmother] }}>
            ▼ {TEAM_NAMES[Team.Archmother]} ahead
          </span>
        </span>
      </div>
      <EChart option={option} className="chart" height={200} group={CHART_GROUP} />
    </section>
  )
}
