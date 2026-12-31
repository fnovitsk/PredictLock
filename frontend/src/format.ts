export function formatClock(seconds: number): string {
  const whole = Math.max(0, Math.round(seconds))
  const minutes = Math.floor(whole / 60)
  return `${String(minutes)}:${String(whole % 60).padStart(2, '0')}`
}

export function formatSouls(souls: number): string {
  return souls >= 10_000 ? `${String(Math.round(souls / 1000))}k` : `${(souls / 1000).toFixed(1)}k`
}

export function formatCompact(value: number): string {
  return value < 1000 ? String(value) : formatSouls(value)
}

export function formatPercent(share: number): string {
  return `${(share * 100).toFixed(0)}%`
}

export function formatStartTime(isoTime: string): string {
  return new Date(isoTime).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })
}

export function formatAgo(milliseconds: number): string {
  const seconds = Math.max(0, Math.round(milliseconds / 1000))
  return seconds < 60 ? `${String(seconds)} s ago` : `${String(Math.floor(seconds / 60))} min ago`
}

export function formatKills(kills: number): string {
  return `${String(kills)} ${kills === 1 ? 'kill' : 'kills'}`
}
