import { heroPortraitUrl, type TimelinePoint } from '../api'
import { formatClock } from '../format'
import type { ObjectiveIcons } from '../hooks/useObjectiveIcons'
import { markersNear, type ChartMarker } from '../markers'
import { swingAt, type SwingSummary } from '../swings'
import { TEAM_COLORS, TEAM_NAMES, Team } from '../teams'
import { AXIS_TEXT, NEUTRAL } from './chartTheme'
import { killsNear, type KillHero, type KillStripData, type NearbyKill } from './killStrip'
import { markerSymbol } from './objectiveIcons'
import { nearestIndex } from './timeAxis'

const RECENT_S = 30
const ICON_PX = 16
const BAR_WIDTH_PX = 190

export interface TooltipData {
  points: TimelinePoint[]
  markers: ChartMarker[]
  icons: ObjectiveIcons | null
  strip: KillStripData | null
  swings: SwingSummary[]
}

export function probabilityTooltip(data: TooltipData, time_s: number): string {
  const times = data.points.map((point) => point.time_s)
  const index = nearestIndex(times, time_s)
  const point = data.points[index]
  if (point === undefined) {
    return ''
  }
  const events = [
    ...markersNear(data.markers, point.time_s).map((marker) => ({
      time_s: marker.time_s,
      html: markerRow(marker, data.icons),
    })),
    ...(data.strip === null ? [] : killsNear(data.strip, point.time_s)).map((kill) => ({
      time_s: kill.time_s,
      html: killRow(kill),
    })),
  ].sort((first, second) => first.time_s - second.time_s)
  return [
    header(point.time_s, data.swings),
    favoredLine(point.p_hidden_king_win),
    splitBar(point.p_hidden_king_win),
    recentChange(data.points, times, index),
    ...(events.length === 0
      ? []
      : [`<div style="${EVENTS_STYLE}">`, ...events.map((event) => event.html), '</div>']),
  ].join('')
}

const ROW_STYLE = 'display:flex;align-items:center;gap:6px;margin-top:3px'
const EVENTS_STYLE = 'margin-top:7px;padding-top:6px;border-top:1px solid rgba(255,255,255,0.08)'
const ROUND_IMG_STYLE = `width:${String(ICON_PX)}px;height:${String(ICON_PX)}px;border-radius:50%;object-fit:cover;object-position:top`

function header(time_s: number, swings: SwingSummary[]): string {
  const swing = swingAt(swings, time_s)
  const badge =
    swing === null
      ? ''
      : `<span style="padding:0 6px;border-radius:3px;font-size:11px;font-weight:600;color:#1a1814;background:${TEAM_COLORS[swings[swing]?.team ?? Team.HiddenKing]}">Swing ${String(swing + 1)}</span>`
  return `<div style="display:flex;justify-content:space-between;gap:16px;color:${AXIS_TEXT}"><span>${formatClock(time_s)}</span>${badge}</div>`
}

function favoredLine(p_hidden_king_win: number): string {
  const favored = p_hidden_king_win >= 0.5 ? Team.HiddenKing : Team.Archmother
  const share = favored === Team.HiddenKing ? p_hidden_king_win : 1 - p_hidden_king_win
  if (Math.round(share * 100) === 50) {
    return '<div style="margin-top:2px;font-size:14px"><b>Even</b> 50%</div>'
  }
  return `<div style="margin-top:2px;font-size:14px"><b style="color:${TEAM_COLORS[favored]}">${TEAM_NAMES[favored]}</b> ${String(Math.round(share * 100))}%</div>`
}

function splitBar(p_hidden_king_win: number): string {
  const hiddenKing = Math.round(p_hidden_king_win * 100)
  return [
    `<div style="display:flex;width:${String(BAR_WIDTH_PX)}px;height:5px;margin-top:5px;border-radius:3px;overflow:hidden">`,
    `<span style="width:${String(hiddenKing)}%;background:${TEAM_COLORS[Team.HiddenKing]}"></span>`,
    `<span style="flex:1;background:${TEAM_COLORS[Team.Archmother]}"></span>`,
    '</div>',
    `<div style="display:flex;justify-content:space-between;width:${String(BAR_WIDTH_PX)}px;font-size:11px;color:${AXIS_TEXT}">`,
    `<span>${TEAM_NAMES[Team.HiddenKing]} ${String(hiddenKing)}%</span>`,
    `<span>${String(100 - hiddenKing)}% ${TEAM_NAMES[Team.Archmother]}</span>`,
    '</div>',
  ].join('')
}

function recentChange(points: TimelinePoint[], times: number[], index: number): string {
  const point = points[index]
  const earlier = points[nearestIndex(times, (point?.time_s ?? 0) - RECENT_S)]
  if (point === undefined || earlier === undefined || earlier.time_s >= point.time_s) {
    return ''
  }
  const change = Math.round((point.p_hidden_king_win - earlier.p_hidden_king_win) * 100)
  if (change === 0) {
    return `<div style="margin-top:4px;font-size:11px;color:${AXIS_TEXT}">No change in the last 30 s</div>`
  }
  const team = change > 0 ? Team.HiddenKing : Team.Archmother
  return `<div style="margin-top:4px;font-size:11px;color:${AXIS_TEXT}"><span style="color:${TEAM_COLORS[team]}">${TEAM_NAMES[team]} +${String(Math.abs(change))}</span> in the last 30 s</div>`
}

function markerRow(marker: ChartMarker, icons: ObjectiveIcons | null): string {
  const color = marker.team === null ? NEUTRAL : TEAM_COLORS[marker.team]
  const { symbol } = markerSymbol(marker, color, icons)
  const icon = symbol.startsWith('image://')
    ? `<img src="${escapeHtml(symbol.slice('image://'.length))}" style="width:${String(ICON_PX)}px;height:${String(ICON_PX)}px;object-fit:contain" />`
    : `<span style="width:8px;height:8px;margin:0 4px;transform:rotate(45deg);background:${color}"></span>`
  return `<div style="${ROW_STYLE}">${icon}<span style="color:${AXIS_TEXT}">${formatClock(marker.time_s)}</span><span style="color:${color}">${escapeHtml(marker.text)}</span></div>`
}

function killRow(kill: NearbyKill): string {
  const color = kill.killerTeam === null ? NEUTRAL : TEAM_COLORS[kill.killerTeam]
  return `<div style="${ROW_STYLE}">${portrait(kill.killer)}<span style="color:${AXIS_TEXT}">›</span>${portrait(kill.victim)}<span style="color:${AXIS_TEXT}">${formatClock(kill.time_s)}</span><span style="color:${color}">${heroName(kill.killer)} killed ${heroName(kill.victim)}</span></div>`
}

function portrait(hero: KillHero | null): string {
  return hero === null
    ? `<span style="width:${String(ICON_PX)}px"></span>`
    : `<img src="${heroPortraitUrl(hero.heroId)}" style="${ROUND_IMG_STYLE}" />`
}

function heroName(hero: KillHero | null): string {
  return hero === null ? 'Unknown' : escapeHtml(hero.name)
}

function escapeHtml(text: string): string {
  return text
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
}
