import { Fragment, useState } from 'react'
import {
  heroPortraitUrl,
  itemImageUrl,
  type DashboardData,
  type ItemEvent,
  type Player,
  type SeriesStat,
} from '../api'
import {
  ITEM_SLOT_COLORS,
  MAX_ABILITY_LEVEL,
  abilityStates,
  ownedItems,
  type AbilityState,
  type OwnedItem,
} from '../builds'
import { nearestIndex } from '../charts/timeAxis'
import { formatClock, formatCompact, formatKills, formatSouls } from '../format'
import type { HeroesById } from '../hooks/useHeroes'
import { useItems, type ItemsById } from '../hooks/useItems'
import type { PlayerToggles } from '../hooks/usePlayerToggles'
import type { PlayerColors } from '../playerColors'
import { TEAM_COLORS, TEAM_NAMES, Team } from '../teams'

interface StatColumn {
  stat: SeriesStat
  label: string
  title: string
  format: (value: number) => string
  best: 'high' | 'none'
}

const STAT_COLUMNS: StatColumn[] = [
  { stat: 'net_worth', label: 'Souls', title: 'Net worth', format: formatSouls, best: 'high' },
  { stat: 'level', label: 'Lvl', title: 'Level', format: String, best: 'high' },
  { stat: 'last_hits', label: 'LH', title: 'Last hits', format: String, best: 'high' },
  { stat: 'denies', label: 'DN', title: 'Denies', format: String, best: 'high' },
  {
    stat: 'player_damage',
    label: 'Dmg',
    title: 'Damage to heroes',
    format: formatCompact,
    best: 'high',
  },
  {
    stat: 'objective_damage',
    label: 'Obj',
    title: 'Objective damage',
    format: formatCompact,
    best: 'high',
  },
  { stat: 'player_healing', label: 'Heal', title: 'Healing', format: formatCompact, best: 'high' },
]

const KDA_STATS: SeriesStat[] = ['kills', 'deaths', 'assists']
const STATS_ROW_COLUMNS = 3 + STAT_COLUMNS.length
const FINAL_STATS: ReadonlySet<SeriesStat> = new Set([
  'kills',
  'deaths',
  'assists',
  'net_worth',
  'level',
])

type PlayerValues = Record<SeriesStat, number>

interface ScoreboardProps {
  data: DashboardData
  heroes: HeroesById
  colors: PlayerColors
  toggles: PlayerToggles
  inProgress: boolean
  builds: boolean
}

export function Scoreboard({ data, heroes, colors, toggles, inProgress, builds }: ScoreboardProps) {
  const [chosenTime, setChosenTime] = useState<number | null>(null)
  const items = useItems()
  const times = data.series_times
  const index = chosenTime === null ? times.length - 1 : nearestIndex(times, chosenTime)
  const atEnd = chosenTime === null
  const values = new Map(
    data.players.map((player) => [player.slot, valuesAt(data, player, index, atEnd)]),
  )
  const best = bestValues([...values.values()])
  const build: BuildContext | null = builds
    ? {
        events: data.item_events,
        items,
        time_s: atEnd ? Number.POSITIVE_INFINITY : (times[index] ?? 0),
      }
    : null
  return (
    <div className="scoreboard-panel">
      {[Team.HiddenKing, Team.Archmother].map((team) => (
        <TeamTable
          key={team}
          team={team}
          players={data.players.filter((player) => player.team === team)}
          values={values}
          best={best}
          build={build}
          heroes={heroes}
          colors={colors}
          toggles={toggles}
        />
      ))}
      {!builds && (
        <p className="muted scoreboard-note">
          Items and ability upgrades appear in the replay once the match ends.
        </p>
      )}
      {times.length > 1 && (
        <div className="scoreboard-time">
          <span className="toggle-label">At</span>
          <strong>
            {atEnd ? (inProgress ? 'Now' : 'Match end') : formatClock(times[index] ?? 0)}
          </strong>
          <input
            type="range"
            min={0}
            max={times.length - 1}
            value={index}
            aria-label="Scoreboard time"
            onChange={(event) => {
              const next = Number(event.target.value)
              setChosenTime(next === times.length - 1 ? null : (times[next] ?? null))
            }}
          />
          <button
            type="button"
            className="segment"
            disabled={atEnd}
            onClick={() => {
              setChosenTime(null)
            }}
          >
            {inProgress ? 'Now' : 'End'}
          </button>
        </div>
      )}
    </div>
  )
}

interface BuildContext {
  events: ItemEvent[]
  items: ItemsById
  time_s: number
}

interface TeamTableProps {
  team: Team
  players: Player[]
  values: ReadonlyMap<number, PlayerValues>
  best: Partial<PlayerValues>
  build: BuildContext | null
  heroes: HeroesById
  colors: PlayerColors
  toggles: PlayerToggles
}

function TeamTable({
  team,
  players,
  values,
  best,
  build,
  heroes,
  colors,
  toggles,
}: TeamTableProps) {
  const rows = players.map((player) => ({ player, values: values.get(player.slot) }))
  const kills = rows.reduce((total, row) => total + (row.values?.kills ?? 0), 0)
  const souls = rows.reduce((total, row) => total + (row.values?.net_worth ?? 0), 0)
  return (
    <table className={`score-table score-table-${team}`}>
      <thead>
        <tr>
          <th className="score-team" style={{ color: TEAM_COLORS[team] }}>
            {TEAM_NAMES[team]}
            <span className="muted">
              {formatKills(kills)} · {formatSouls(souls)} souls
            </span>
          </th>
          {build && <th className="score-abilities-head">Abilities</th>}
          <th className="score-kda-head" title="Kills / deaths / assists">
            K/D/A
          </th>
          {STAT_COLUMNS.map((column) => (
            <th key={column.stat} title={column.title}>
              {column.label}
            </th>
          ))}
          {build && <th className="score-items-head">Items</th>}
        </tr>
      </thead>
      <tbody>
        {rows.map(({ player, values: row }) => {
          const hero = heroes.get(player.hero_id)
          const heroName = hero?.name ?? `Hero ${String(player.hero_id)}`
          const hidden = toggles.hidden.has(player.slot)
          const owned = build
            ? ownedItems(build.events, build.items, player.slot, build.time_s)
            : []
          const rowClass = hidden ? 'score-row score-row-hidden' : 'score-row'
          const toggle = () => {
            toggles.toggle(player.slot)
          }
          return (
            <Fragment key={player.slot}>
              <tr
                className={rowClass}
                title={
                  hidden ? 'Hidden in the charts; click to show' : 'Click to hide in the charts'
                }
                onClick={toggle}
              >
                <td className="score-player">
                  <span className="score-player-inner">
                    <span className="score-portrait" style={{ borderColor: TEAM_COLORS[team] }}>
                      <img src={heroPortraitUrl(player.hero_id)} alt="" />
                    </span>
                    <span
                      className="score-color"
                      style={{ background: colors.get(player.slot) ?? 'transparent' }}
                    />
                    {player.name ? (
                      <span className="score-names">
                        <span className="score-name">{player.name}</span>
                        <span className="score-hero muted">{heroName}</span>
                      </span>
                    ) : (
                      <span className="score-name">{heroName}</span>
                    )}
                  </span>
                </td>
                {build && (
                  <td className="score-abilities">
                    <Abilities
                      states={abilityStates(
                        build.events,
                        build.items,
                        hero?.abilities ?? [],
                        player.slot,
                        build.time_s,
                      )}
                    />
                  </td>
                )}
                <td className="score-kda">
                  {KDA_STATS.map((stat) => String(row?.[stat] ?? 0)).join(' / ')}
                </td>
                {STAT_COLUMNS.map((column) => {
                  const value = row?.[column.stat] ?? 0
                  const isBest = column.best === 'high' && value > 0 && value === best[column.stat]
                  return (
                    <td key={column.stat} className={isBest ? 'score-best' : undefined}>
                      {column.format(value)}
                    </td>
                  )
                })}
                {build && (
                  <td className="score-items">
                    <Items owned={owned} />
                  </td>
                )}
              </tr>
              {build && (
                <tr className={`${rowClass} score-items-row`} onClick={toggle}>
                  <td colSpan={STATS_ROW_COLUMNS}>
                    <Items owned={owned} />
                  </td>
                </tr>
              )}
            </Fragment>
          )
        })}
      </tbody>
    </table>
  )
}

function Abilities({ states }: { states: AbilityState[] }) {
  return (
    <span className="ability-list">
      {states.map((state) => (
        <span
          key={state.id}
          className={state.unlocked ? 'ability' : 'ability ability-locked'}
          title={`${state.item?.name ?? 'Ability'}${state.unlocked ? ` · ${String(state.level)} of ${String(MAX_ABILITY_LEVEL)} upgrades` : ' · not unlocked'}`}
        >
          <img src={itemImageUrl(state.id)} alt="" />
          <span className="ability-pips">
            {Array.from({ length: MAX_ABILITY_LEVEL }, (_, pip) => (
              <span key={pip} className={pip < state.level ? 'pip pip-on' : 'pip'} />
            ))}
          </span>
        </span>
      ))}
    </span>
  )
}

function Items({ owned }: { owned: OwnedItem[] }) {
  return (
    <span className="item-list">
      {owned.map(({ item, boughtS }) => (
        <span
          key={`${String(item.id)}-${String(boughtS)}`}
          className="item"
          style={{ borderColor: ITEM_SLOT_COLORS[item.slot ?? ''] ?? 'var(--control-border)' }}
          title={`${item.name} · tier ${String(item.tier ?? '?')} · ${String(item.cost ?? '?')} souls · bought at ${formatClock(boughtS)}`}
        >
          <img src={itemImageUrl(item.id)} alt={item.name} />
        </span>
      ))}
    </span>
  )
}

function valuesAt(
  data: DashboardData,
  player: Player,
  index: number,
  atEnd: boolean,
): PlayerValues {
  const series = data.player_series.find((candidate) => candidate.slot === player.slot)
  const values = {} as PlayerValues
  for (const column of [...KDA_STATS, ...STAT_COLUMNS.map((stat) => stat.stat)]) {
    const fromSeries = series?.[column][index]
    const final = FINAL_STATS.has(column) ? finalValue(player, column) : undefined
    values[column] = (atEnd ? final : undefined) ?? fromSeries ?? final ?? 0
  }
  return values
}

function finalValue(player: Player, stat: SeriesStat): number | undefined {
  switch (stat) {
    case 'kills':
    case 'deaths':
    case 'assists':
    case 'net_worth':
    case 'level':
      return player[stat]
    default:
      return undefined
  }
}

function bestValues(rows: PlayerValues[]): Partial<PlayerValues> {
  const best: Partial<PlayerValues> = {}
  for (const column of STAT_COLUMNS) {
    const values = rows.map((row) => row[column.stat])
    const top = Math.max(0, ...values)
    if (values.filter((value) => value === top).length === 1) {
      best[column.stat] = top
    }
  }
  return best
}
