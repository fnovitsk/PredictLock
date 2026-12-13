import { useMemo, useState, type ReactNode } from 'react'
import type { DashboardData } from '../api'
import { useHeroes } from '../hooks/useHeroes'
import { usePlayerToggles } from '../hooks/usePlayerToggles'
import { playerColors } from '../playerColors'
import { summarizeSwing, swingAt } from '../swings'
import { MatchHeader } from './MatchHeader'
import { PlayerPanel } from './PlayerPanel'
import { ProbabilityChart } from './ProbabilityChart'
import { SoulsLeadChart } from './SoulsLeadChart'
import { SwingList } from './SwingList'

interface DashboardProps {
  data: DashboardData
  inProgress: boolean
  builds: boolean
  children?: ReactNode
}

export function Dashboard({ data, inProgress, builds, children }: DashboardProps) {
  const heroes = useHeroes()
  const toggles = usePlayerToggles()
  const kills = useMemo(
    () => ({ kills: data.kills, players: data.players, heroes }),
    [data.kills, data.players, heroes],
  )
  const colors = useMemo(() => playerColors(data.players), [data.players])
  const swings = useMemo(() => data.swings.map(summarizeSwing), [data.swings])
  const [hoverTime, setHoverTime] = useState<number | null>(null)
  const [focusedSwing, setFocusedSwing] = useState<number | null>(null)
  const focused = focusedSwing === null ? undefined : swings[focusedSwing]
  return (
    <>
      <MatchHeader
        timeline={data}
        heroes={heroes}
        colors={colors}
        toggles={toggles}
        inProgress={inProgress}
      >
        {children}
      </MatchHeader>
      <div className="dashboard-top">
        <div className="dashboard-charts">
          <ProbabilityChart
            timeline={data}
            kills={kills}
            swings={swings}
            focusTime={focused === undefined ? null : (focused.start_s + focused.end_s) / 2}
            onAxisTime={setHoverTime}
          />
          <SoulsLeadChart data={data} />
        </div>
        <SwingList
          swings={swings}
          active={focusedSwing ?? (hoverTime === null ? null : swingAt(swings, hoverTime))}
          onFocus={setFocusedSwing}
        />
      </div>
      <PlayerPanel
        data={data}
        heroes={heroes}
        colors={colors}
        toggles={toggles}
        inProgress={inProgress}
        builds={builds}
      />
    </>
  )
}
