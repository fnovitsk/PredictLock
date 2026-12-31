import { formatClock } from '../format'
import { AXIS_LABEL, GRIDLINE } from './chartTheme'

export const GRID_SIDES = { left: 16, right: 56 }
export const CHART_GROUP = 'match'

const LONG_MATCH_S = 3600
const SHORT_MATCH_S = 900

export function timeAxis(duration_s: number, labelMargin: number | null) {
  return {
    type: 'value',
    min: 0,
    max: duration_s,
    interval: timeAxisInterval(duration_s),
    axisLabel:
      labelMargin === null
        ? { show: false }
        : {
            ...AXIS_LABEL,
            margin: labelMargin,
            hideOverlap: true,
            formatter: (value: number) => formatClock(value),
          },
    axisLine: { show: false },
    axisTick: { show: false },
    splitLine: { show: false },
  }
}

export function valueAxis(formatter: (value: number) => string) {
  return {
    type: 'value',
    position: 'right',
    splitNumber: 4,
    axisLabel: { ...AXIS_LABEL, formatter },
    axisLine: { show: false },
    axisTick: { show: false },
    splitLine: { lineStyle: { color: GRIDLINE } },
  }
}

export function axisTime(params: unknown): number {
  const first: unknown = Array.isArray(params) ? params[0] : params
  if (typeof first === 'object' && first !== null && 'axisValue' in first) {
    return Number(first.axisValue)
  }
  return 0
}

export function nearestIndex(times: number[], time_s: number): number {
  let low = 0
  let high = times.length - 1
  while (low < high) {
    const middle = Math.floor((low + high) / 2)
    if ((times[middle] ?? 0) < time_s) {
      low = middle + 1
    } else {
      high = middle
    }
  }
  const before = times[low - 1]
  const after = times[low]
  if (before !== undefined && after !== undefined && time_s - before < after - time_s) {
    return low - 1
  }
  return low
}

function timeAxisInterval(duration_s: number): number {
  if (duration_s > LONG_MATCH_S) {
    return 600
  }
  return duration_s > SHORT_MATCH_S ? 300 : 60
}
