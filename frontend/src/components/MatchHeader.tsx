import type { ReactNode } from 'react'
import { heroPortraitUrl, type DashboardData, type Player } from '../api'
import { formatClock, formatKills, formatSouls } from '../format'
import type { HeroesById } from '../hooks/useHeroes'
import type { PlayerToggles } from '../hooks/usePlayerToggles'
import type { PlayerColors } from '../playerColors'
import { TEAM_COLORS, TEAM_NAMES, Team } from '../teams'

interface MatchHeaderProps {
  timeline: DashboardData
  heroes: HeroesById
  colors: PlayerColors
  toggles: PlayerToggles
  inProgress: boolean
  children?: ReactNode
}

export function MatchHeader({
  timeline,
  heroes,
  colors,
  toggles,
  inProgress,
  children,
}: MatchHeaderProps) {
  const winner = timeline.winning_team
  return (
    <header className="match-header">
      <div className="scoreboard">
        <TeamSide
          team={Team.HiddenKing}
          players={timeline.players}
          heroes={heroes}
          colors={colors}
          toggles={toggles}
        />
        <div className="scoreboard-center">
          <span className="clock">{formatClock(timeline.duration_s)}</span>
          <h2>
            {inProgress ? (
              'In progress'
            ) : winner === null ? (
              'No winner recorded'
            ) : (
              <>
                <span style={{ color: TEAM_COLORS[winner] }}>{TEAM_NAMES[winner]}</span> won
              </>
            )}
          </h2>
          <div className="team-scores">
            <TeamScore team={Team.HiddenKing} players={timeline.players} />
            <TeamScore team={Team.Archmother} players={timeline.players} />
          </div>
        </div>
        <TeamSide
          team={Team.Archmother}
          players={timeline.players}
          heroes={heroes}
          colors={colors}
          toggles={toggles}
        />
      </div>
      {children}
    </header>
  )
}

interface TeamSideProps {
  team: Team
  players: Player[]
  heroes: HeroesById
  colors: PlayerColors
  toggles: PlayerToggles
}

function TeamSide({ team, players, heroes, colors, toggles }: TeamSideProps) {
  const members = players.filter((player) => player.team === team)
  return (
    <div className={`team-side team-side-${team}`}>
      <div className="team-title" style={{ color: TEAM_COLORS[team] }}>
        {TEAM_NAMES[team]}
        <span className="muted">
          {formatKills(sum(members, 'kills'))} · {formatSouls(sum(members, 'net_worth'))} souls
        </span>
      </div>
      <div className="portraits">
        {members.map((player) => (
          <PlayerPortrait
            key={player.slot}
            player={player}
            heroName={heroes.get(player.hero_id)?.name ?? `Hero ${String(player.hero_id)}`}
            color={colors.get(player.slot) ?? 'transparent'}
            hidden={toggles.hidden.has(player.slot)}
            onToggle={() => {
              toggles.toggle(player.slot)
            }}
          />
        ))}
      </div>
    </div>
  )
}

interface PlayerPortraitProps {
  player: Player
  heroName: string
  color: string
  hidden: boolean
  onToggle: () => void
}

function PlayerPortrait({ player, heroName, color, hidden, onToggle }: PlayerPortraitProps) {
  const kda = `${String(player.kills)}/${String(player.deaths)}/${String(player.assists)}`
  return (
    <button
      type="button"
      className={hidden ? 'portrait portrait-hidden' : 'portrait'}
      aria-pressed={!hidden}
      title={`${heroName} · ${kda} · ${formatSouls(player.net_worth)} souls · level ${String(player.level)}${hidden ? ' · hidden in charts' : ''}`}
      onClick={onToggle}
    >
      <span className="portrait-image" style={{ borderColor: TEAM_COLORS[player.team] }}>
        <img src={heroPortraitUrl(player.hero_id)} alt={heroName} />
      </span>
      <span className="portrait-kda">{kda}</span>
      <span className="portrait-souls">{formatSouls(player.net_worth)}</span>
      <span className="portrait-color" style={{ background: color }} />
    </button>
  )
}

function TeamScore({ team, players }: { team: Team; players: Player[] }) {
  const kills = sum(
    players.filter((player) => player.team === team),
    'kills',
  )
  return (
    <span className={`team-score team-score-${team}`} title={`${TEAM_NAMES[team]} kills`}>
      {kills}
    </span>
  )
}

function sum(players: Player[], field: 'kills' | 'net_worth'): number {
  return players.reduce((total, player) => total + player[field], 0)
}
