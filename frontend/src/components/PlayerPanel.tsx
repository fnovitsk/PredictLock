import { useState } from 'react'
import type { DashboardData } from '../api'
import type { HeroesById } from '../hooks/useHeroes'
import type { PlayerToggles } from '../hooks/usePlayerToggles'
import type { PlayerColors } from '../playerColors'
import { PlayerStatsChart } from './PlayerStatsChart'
import { Scoreboard } from './Scoreboard'

type PanelTab = 'scoreboard' | 'player_stats'

const TABS: { value: PanelTab; label: string }[] = [
  { value: 'scoreboard', label: 'Scoreboard' },
  { value: 'player_stats', label: 'Player stats' },
]

const TAB_STORAGE_KEY = 'predictlock.playerPanelTab'

interface PlayerPanelProps {
  data: DashboardData
  heroes: HeroesById
  colors: PlayerColors
  toggles: PlayerToggles
  inProgress: boolean
  builds: boolean
}

export function PlayerPanel({
  data,
  heroes,
  colors,
  toggles,
  inProgress,
  builds,
}: PlayerPanelProps) {
  const [tab, setTab] = useState<PanelTab>(storedTab)
  const choose = (next: PanelTab) => {
    setTab(next)
    window.localStorage.setItem(TAB_STORAGE_KEY, next)
  }
  return (
    <section className="player-panel">
      <div className="panel-tabs" role="tablist">
        {TABS.map((option) => (
          <button
            key={option.value}
            type="button"
            role="tab"
            aria-selected={tab === option.value}
            className={tab === option.value ? 'panel-tab panel-tab-on' : 'panel-tab'}
            onClick={() => {
              choose(option.value)
            }}
          >
            {option.label}
          </button>
        ))}
      </div>
      {tab === 'scoreboard' ? (
        <Scoreboard
          data={data}
          heroes={heroes}
          colors={colors}
          toggles={toggles}
          inProgress={inProgress}
          builds={builds}
        />
      ) : (
        <PlayerStatsChart timeline={data} heroes={heroes} colors={colors} toggles={toggles} />
      )}
    </section>
  )
}

function storedTab(): PanelTab {
  const stored = window.localStorage.getItem(TAB_STORAGE_KEY)
  return TABS.find((option) => option.value === stored)?.value ?? 'scoreboard'
}
