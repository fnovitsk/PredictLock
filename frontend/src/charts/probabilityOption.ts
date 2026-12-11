import type { Timeline, TimelinePoint } from '../api'
import { formatClock, formatPercent } from '../format'
import { markersNear, type ChartMarker } from '../markers'
import { TEAM_COLORS, TEAM_NAMES, Team } from '../teams'
import type { ChartOption } from './echarts'

const BASELINE = 50
const LONG_MATCH_S = 3600
const SHORT_MATCH_S = 900
const AXIS_TEXT = '#8b9099'
const GRIDLINE = 'rgba(255, 255, 255, 0.06)'
const BASELINE_COLOR = 'rgba(255, 255, 255, 0.35)'
const NEUTRAL = '#9a9a9a'
const TOOLTIP_BACKGROUND = 'rgba(20, 22, 27, 0.96)'

export interface ChartData extends Pick<
  Timeline,
  'duration_s' | 'points' | 'objectives' | 'mid_boss'
> {
  gapAfterS?: number
}

export function probabilityOption(timeline: ChartData, markers: ChartMarker[]): ChartOption {
  return {
    animation: false,
    grid: { left: 16, right: 56, top: 28, bottom: 36 },
    xAxis: {
      type: 'value',
      min: 0,
      max: timeline.duration_s,
      interval: axisInterval(timeline.duration_s),
      axisLabel: { color: AXIS_TEXT, formatter: (value: number) => formatClock(value) },
      axisLine: { lineStyle: { color: GRIDLINE } },
      axisTick: { show: false },
      splitLine: { show: false },
    },
    yAxis: {
      type: 'value',
      position: 'right',
      min: -BASELINE,
      max: BASELINE,
      interval: 25,
      axisLabel: {
        color: AXIS_TEXT,
        formatter: (value: number) => `${String(value + BASELINE)}%`,
      },
      splitLine: { lineStyle: { color: GRIDLINE } },
    },
    visualMap: {
      show: false,
      seriesIndex: 0,
      dimension: 1,
      pieces: [
        { min: 0, max: BASELINE, color: TEAM_COLORS[Team.HiddenKing] },
        { min: -BASELINE, max: 0, color: TEAM_COLORS[Team.Archmother] },
      ],
    },
    tooltip: {
      trigger: 'axis',
      backgroundColor: TOOLTIP_BACKGROUND,
      borderColor: GRIDLINE,
      textStyle: { color: '#e6e6e6' },
      axisPointer: { type: 'line', lineStyle: { color: AXIS_TEXT } },
      formatter: (params: unknown) => tooltipHtml(timeline.points, markers, axisValue(params)),
    },
    series: [
      {
        type: 'line',
        data: seriesData(timeline.points, timeline.gapAfterS),
        symbol: 'none',
        lineStyle: { width: 2 },
        areaStyle: { opacity: 0.28 },
        markLine: {
          silent: true,
          symbol: 'none',
          label: { show: false },
          data: [
            { yAxis: 0, lineStyle: { color: BASELINE_COLOR, type: 'solid', width: 1 } },
            ...markers.map((marker) => ({
              xAxis: marker.time_s,
              lineStyle: { color: markerColor(marker), type: [3, 5], width: 1, opacity: 0.35 },
            })),
          ],
        },
        markPoint: {
          silent: true,
          label: { show: false },
          data: markers.map((marker) => ({
            coord: [marker.time_s, BASELINE],
            symbol: 'diamond',
            symbolSize: 11,
            itemStyle: { color: markerColor(marker), borderColor: '#101216', borderWidth: 1 },
          })),
        },
      },
    ],
  }
}

function axisInterval(duration_s: number): number {
  if (duration_s > LONG_MATCH_S) {
    return 600
  }
  return duration_s > SHORT_MATCH_S ? 300 : 60
}

function seriesData(points: TimelinePoint[], gapAfterS?: number): [number, number | null][] {
  const data: [number, number | null][] = []
  let previous: TimelinePoint | undefined
  for (const point of points) {
    if (
      gapAfterS !== undefined &&
      previous !== undefined &&
      point.time_s - previous.time_s > gapAfterS
    ) {
      data.push([previous.time_s + 1, null])
    }
    data.push([point.time_s, point.p_hidden_king_win * 100 - BASELINE])
    previous = point
  }
  return data
}

function markerColor(marker: ChartMarker): string {
  return marker.team === null ? NEUTRAL : TEAM_COLORS[marker.team]
}

function axisValue(params: unknown): number {
  const first: unknown = Array.isArray(params) ? params[0] : params
  if (typeof first === 'object' && first !== null && 'axisValue' in first) {
    return Number(first.axisValue)
  }
  return 0
}

function tooltipHtml(points: TimelinePoint[], markers: ChartMarker[], time_s: number): string {
  const point = nearestPoint(points, time_s)
  if (point === undefined) {
    return ''
  }
  const favored = point.p_hidden_king_win >= 0.5 ? Team.HiddenKing : Team.Archmother
  const share = favored === Team.HiddenKing ? point.p_hidden_king_win : 1 - point.p_hidden_king_win
  const lines = [
    `<div style="color:${AXIS_TEXT}">${formatClock(point.time_s)}</div>`,
    `<div><b style="color:${TEAM_COLORS[favored]}">${TEAM_NAMES[favored]}</b> ${formatPercent(share)}</div>`,
    ...markersNear(markers, point.time_s).map(
      (marker) =>
        `<div style="color:${markerColor(marker)}">${formatClock(marker.time_s)} ${marker.text}</div>`,
    ),
  ]
  return lines.join('')
}

function nearestPoint(points: TimelinePoint[], time_s: number): TimelinePoint | undefined {
  let low = 0
  let high = points.length - 1
  while (low < high) {
    const middle = Math.floor((low + high) / 2)
    const point = points[middle]
    if (point !== undefined && point.time_s < time_s) {
      low = middle + 1
    } else {
      high = middle
    }
  }
  const after = points[low]
  const before = points[low - 1]
  if (before !== undefined && after !== undefined) {
    return time_s - before.time_s <= after.time_s - time_s ? before : after
  }
  return after ?? before
}
