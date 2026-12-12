import type { PlayerSeries } from '../api'
import { formatClock, formatSouls } from '../format'
import { AXIS_TEXT, CHART_FONT, CROSSHAIR, TOOLTIP_STYLE } from './chartTheme'
import type { ChartOption } from './echarts'
import { GRID_SIDES, axisTime, nearestIndex, timeAxis, valueAxis } from './timeAxis'

const LABEL_MARGIN = 10
const PLAYER_LINE_WIDTH = 2

export type PlayerStat = 'net_worth' | 'kills' | 'level' | 'player_damage' | 'player_healing'

export const PLAYER_STATS: { value: PlayerStat; label: string }[] = [
  { value: 'net_worth', label: 'Souls' },
  { value: 'kills', label: 'Kills' },
  { value: 'level', label: 'Level' },
  { value: 'player_damage', label: 'Damage' },
  { value: 'player_healing', label: 'Healing' },
]

const LARGE_STATS: ReadonlySet<PlayerStat> = new Set([
  'net_worth',
  'player_damage',
  'player_healing',
])

export interface PlayerLine {
  series: PlayerSeries
  name: string
  color: string
}

export function playerStatsOption(
  duration_s: number,
  times: number[],
  lines: PlayerLine[],
  stat: PlayerStat,
): ChartOption {
  const axisFormat = LARGE_STATS.has(stat) ? formatLarge : (value: number) => String(value)
  return {
    animation: false,
    textStyle: { fontFamily: CHART_FONT },
    grid: { ...GRID_SIDES, top: 14, bottom: 30 },
    xAxis: timeAxis(duration_s, LABEL_MARGIN),
    yAxis: { ...valueAxis(axisFormat), min: 0, minInterval: 1 },
    tooltip: {
      trigger: 'axis',
      ...TOOLTIP_STYLE,
      axisPointer: { type: 'line', lineStyle: { color: CROSSHAIR } },
      formatter: (params: unknown) => tooltipHtml(times, lines, stat, axisTime(params)),
    },
    series: lines.map((line) => ({
      type: 'line',
      name: line.name,
      data: times.map((time, index) => [time, line.series[stat][index] ?? 0]),
      symbol: 'none',
      color: line.color,
      lineStyle: { width: PLAYER_LINE_WIDTH },
      emphasis: { disabled: true },
    })),
  }
}

function tooltipHtml(
  times: number[],
  lines: PlayerLine[],
  stat: PlayerStat,
  time_s: number,
): string {
  const index = nearestIndex(times, time_s)
  const rows = lines
    .map((line) => ({ line, value: line.series[stat][index] ?? 0 }))
    .sort((first, second) => second.value - first.value)
    .map(
      ({ line, value }) =>
        `<div style="display:flex;justify-content:space-between;gap:16px"><span><span style="color:${line.color}">●</span> ${line.name}</span><b>${value.toLocaleString('en-US')}</b></div>`,
    )
  return [
    `<div style="color:${AXIS_TEXT}">${formatClock(times[index] ?? time_s)}</div>`,
    ...rows,
  ].join('')
}

function formatLarge(value: number): string {
  return value === 0 ? '0' : formatSouls(value)
}
