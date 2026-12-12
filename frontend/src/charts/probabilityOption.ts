import type { Timeline, TimelinePoint } from '../api'
import type { ChartMarker } from '../markers'
import { TEAM_COLORS, Team } from '../teams'
import {
  AXIS_LABEL,
  BASELINE_COLOR,
  CHART_BACKGROUND,
  CHART_FONT,
  CROSSHAIR,
  GRIDLINE,
  LINE_WIDTH,
  NEUTRAL,
  TOOLTIP_STYLE,
} from './chartTheme'
import type { ObjectiveIcons } from '../hooks/useObjectiveIcons'
import type { ChartOption } from './echarts'
import { killStripSeries, type KillStripData, type KillStripLayout } from './killStrip'
import { markerSymbol } from './objectiveIcons'
import { probabilityTooltip } from './probabilityTooltip'
import { GRID_SIDES, axisTime, timeAxis } from './timeAxis'
import type { SwingSummary } from '../swings'

const BASELINE = 50
const SWING_AREA_OPACITY = 0.14
const ICON_GAP = 3
const PLOT_TOP = 32
const PLOT_HEIGHT = 330
const TIME_LABEL_MARGIN = 32
const STRIP_GAP = 34
const STRIP_LABEL_MARGIN = 10
const STRIP_BOTTOM = 30

export interface ChartData extends Pick<
  Timeline,
  'duration_s' | 'points' | 'objectives' | 'mid_boss'
> {
  gapAfterS?: number
}

export interface ChartStrip {
  data: KillStripData
  layout: KillStripLayout
}

export function probabilityChartHeight(strip: ChartStrip | null): number {
  const plotBottom = PLOT_TOP + PLOT_HEIGHT
  return strip === null
    ? plotBottom + TIME_LABEL_MARGIN + 26
    : plotBottom + STRIP_GAP + strip.layout.height + STRIP_BOTTOM
}

export function probabilityOption(
  timeline: ChartData,
  markers: ChartMarker[],
  icons: ObjectiveIcons | null,
  strip: ChartStrip | null,
  swings: SwingSummary[],
): ChartOption {
  const plotGrid = { ...GRID_SIDES, top: PLOT_TOP, height: PLOT_HEIGHT }
  const probabilityAxis = {
    type: 'value',
    position: 'right',
    min: -BASELINE,
    max: BASELINE,
    interval: 25,
    axisLabel: {
      ...AXIS_LABEL,
      formatter: (value: number) => `${String(value + BASELINE)}%`,
    },
    axisLine: { show: false },
    axisTick: { show: false },
    splitLine: { lineStyle: { color: GRIDLINE } },
  }
  return {
    animation: false,
    textStyle: { fontFamily: CHART_FONT },
    grid:
      strip === null
        ? [plotGrid]
        : [
            plotGrid,
            {
              ...GRID_SIDES,
              top: PLOT_TOP + PLOT_HEIGHT + STRIP_GAP,
              height: strip.layout.height,
            },
          ],
    axisPointer: { link: [{ xAxisIndex: 'all' }] },
    xAxis:
      strip === null
        ? [timeAxis(timeline.duration_s, TIME_LABEL_MARGIN)]
        : [
            { ...timeAxis(timeline.duration_s, null), gridIndex: 0 },
            { ...timeAxis(timeline.duration_s, STRIP_LABEL_MARGIN), gridIndex: 1 },
          ],
    yAxis:
      strip === null
        ? [probabilityAxis]
        : [
            probabilityAxis,
            {
              type: 'value',
              gridIndex: 1,
              min: -strip.layout.lanes.archmother,
              max: strip.layout.lanes.hidden_king,
              show: false,
            },
          ],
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
      ...TOOLTIP_STYLE,
      axisPointer: { type: 'line', lineStyle: { color: CROSSHAIR } },
      formatter: (params: unknown) =>
        probabilityTooltip(
          { points: timeline.points, markers, icons, strip: strip?.data ?? null, swings },
          axisTime(params),
        ),
    },
    series: [
      {
        type: 'line',
        data: seriesData(timeline.points, timeline.gapAfterS),
        symbol: 'none',
        lineStyle: { width: LINE_WIDTH },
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
        markArea: swingAreas(swings),
        markPoint: {
          silent: true,
          label: { show: false },
          data: markers.map((marker) => markerPoint(marker, icons)),
        },
      },
      ...(strip === null ? [] : [killStripSeries(strip.data, strip.layout)]),
    ],
  }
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

function markerPoint(marker: ChartMarker, icons: ObjectiveIcons | null) {
  const color = markerColor(marker)
  const { symbol, size } = markerSymbol(marker, color, icons)
  const offset = size / 2 + ICON_GAP
  return {
    coord: [marker.time_s, markerEdge(marker)],
    symbol,
    symbolSize: size,
    symbolKeepAspect: true,
    symbolOffset: [0, markerEdge(marker) > 0 ? -offset : offset],
    itemStyle: { color, borderColor: CHART_BACKGROUND, borderWidth: 1 },
  }
}

function markerEdge(marker: ChartMarker): number {
  return marker.team === Team.Archmother ? -BASELINE : BASELINE
}

function markerColor(marker: ChartMarker): string {
  return marker.team === null ? NEUTRAL : TEAM_COLORS[marker.team]
}

function swingAreas(swings: SwingSummary[]) {
  return {
    silent: true,
    data: swings.map((swing, index) => [
      {
        xAxis: swing.start_s,
        itemStyle: { color: TEAM_COLORS[swing.team], opacity: SWING_AREA_OPACITY },
        label: {
          show: true,
          position: 'insideBottom',
          distance: 4,
          color: TEAM_COLORS[swing.team],
          fontFamily: CHART_FONT,
          fontSize: 11,
          fontWeight: 600,
          formatter: String(index + 1),
        },
      },
      { xAxis: swing.end_s },
    ]),
  }
}
