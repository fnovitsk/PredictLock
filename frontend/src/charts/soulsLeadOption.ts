import type { PlayerSeries, Player } from '../api'
import { formatClock, formatSouls } from '../format'
import { TEAM_COLORS, TEAM_NAMES, Team } from '../teams'
import {
  AXIS_TEXT,
  BASELINE_COLOR,
  CHART_FONT,
  CROSSHAIR,
  LINE_WIDTH,
  TOOLTIP_STYLE,
} from './chartTheme'
import type { ChartOption } from './echarts'
import { GRID_SIDES, axisTime, nearestIndex, timeAxis, valueAxis } from './timeAxis'

const LABEL_MARGIN = 10

export interface SoulsLeadData {
  duration_s: number
  series_times: number[]
  players: Player[]
  player_series: PlayerSeries[]
}

export function soulsLead(data: SoulsLeadData): number[] {
  const teams = new Map(data.players.map((player) => [player.slot, player.team]))
  const lead = data.series_times.map(() => 0)
  for (const series of data.player_series) {
    const sign = teams.get(series.slot) === Team.HiddenKing ? 1 : -1
    series.net_worth.forEach((souls, index) => {
      lead[index] = (lead[index] ?? 0) + sign * souls
    })
  }
  return lead
}

export function soulsLeadOption(data: SoulsLeadData, lead: number[]): ChartOption {
  const limit = niceLimit(Math.max(1000, ...lead.map(Math.abs)))
  return {
    animation: false,
    textStyle: { fontFamily: CHART_FONT },
    grid: { ...GRID_SIDES, top: 12, bottom: 30 },
    xAxis: timeAxis(data.duration_s, LABEL_MARGIN),
    yAxis: {
      ...valueAxis((value: number) => (value === 0 ? '0' : formatSouls(Math.abs(value)))),
      min: -limit,
      max: limit,
      interval: limit / 2,
    },
    visualMap: {
      show: false,
      seriesIndex: 0,
      dimension: 1,
      pieces: [
        { min: 0, max: limit, color: TEAM_COLORS[Team.HiddenKing] },
        { min: -limit, max: 0, color: TEAM_COLORS[Team.Archmother] },
      ],
    },
    tooltip: {
      trigger: 'axis',
      ...TOOLTIP_STYLE,
      axisPointer: { type: 'line', lineStyle: { color: CROSSHAIR } },
      formatter: (params: unknown) => tooltipHtml(data.series_times, lead, axisTime(params)),
    },
    series: [
      {
        type: 'line',
        data: data.series_times.map((time, index) => [time, lead[index] ?? 0]),
        symbol: 'none',
        lineStyle: { width: LINE_WIDTH },
        areaStyle: { opacity: 0.28 },
        markLine: {
          silent: true,
          symbol: 'none',
          label: { show: false },
          data: [{ yAxis: 0, lineStyle: { color: BASELINE_COLOR, type: 'solid', width: 1 } }],
        },
      },
    ],
  }
}

function tooltipHtml(times: number[], lead: number[], time_s: number): string {
  const index = nearestIndex(times, time_s)
  const value = lead[index] ?? 0
  const team = value >= 0 ? Team.HiddenKing : Team.Archmother
  return [
    `<div style="color:${AXIS_TEXT}">${formatClock(times[index] ?? time_s)}</div>`,
    value === 0
      ? '<div>Souls even</div>'
      : `<div><b style="color:${TEAM_COLORS[team]}">${TEAM_NAMES[team]}</b> +${Math.abs(value).toLocaleString('en-US')} souls</div>`,
  ].join('')
}

function niceLimit(value: number): number {
  const step = 10 ** Math.floor(Math.log10(value))
  return Math.ceil(value / step) * step
}
