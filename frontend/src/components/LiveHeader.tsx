import { useEffect, useState } from 'react'
import { formatAgo, formatClock } from '../format'
import type { LiveTimeline } from '../hooks/useLiveTimeline'
import { TEAM_COLORS, TEAM_NAMES } from '../teams'

const LATE_START_S = 30
const TICK_MS = 1000

interface LiveHeaderProps {
  live: LiveTimeline
  connected: boolean
  onOpenReplay: () => void
}

export function LiveHeader({ live, connected, onOpenReplay }: LiveHeaderProps) {
  const ended = live.status === 'ended'
  const now = useNow(!ended)
  const first = live.points.at(0)
  const last = live.points.at(-1)
  return (
    <header className="match-header">
      <h2>
        <span className={ended ? 'live-badge live-badge-ended' : 'live-badge'}>
          {ended ? 'Ended' : 'Live'}
        </span>{' '}
        <MatchTitle live={live} />
        {last !== undefined && <span className="muted"> · {formatClock(last.time_s)}</span>}
      </h2>
      <p className="muted">
        Match {live.match_id} · {statusText(live, connected, now)}
      </p>
      {first !== undefined && first.time_s > LATE_START_S && (
        <p className="muted">
          Following since {formatClock(first.time_s)}. There's no data from before the stream
          started.
        </p>
      )}
      {ended && (
        <p className="replay-offer">
          <button type="button" onClick={onOpenReplay}>
            Open as replay
          </button>{' '}
          <span className="muted">Full match data can take a few hours to appear.</span>
        </p>
      )}
    </header>
  )
}

function MatchTitle({ live }: { live: LiveTimeline }) {
  const winner = live.winning_team
  if (live.status !== 'ended') {
    return <>Match in progress</>
  }
  if (winner === null) {
    return <>No winner recorded</>
  }
  return (
    <>
      <span style={{ color: TEAM_COLORS[winner] }}>{TEAM_NAMES[winner]}</span> won
    </>
  )
}

function statusText(live: LiveTimeline, connected: boolean, now: number): string {
  if (!connected) {
    return 'Lost the connection to the backend, reconnecting…'
  }
  switch (live.status) {
    case 'connecting':
      return 'Connecting to the live stream…'
    case 'waiting_for_relay':
      return 'Waiting for the broadcast relay…'
    case 'reconnecting':
      return 'Reconnecting to the live stream…'
    case 'ended':
      return 'Final'
    case 'failed':
      return 'Stopped'
    case 'live':
      return live.last_data_at === null
        ? 'Live'
        : `latest data ${formatAgo(now - live.last_data_at.getTime())}`
  }
}

function useNow(ticking: boolean): number {
  const [now, setNow] = useState(Date.now)
  useEffect(() => {
    if (!ticking) {
      return
    }
    const timer = window.setInterval(() => {
      setNow(Date.now())
    }, TICK_MS)
    return () => {
      window.clearInterval(timer)
    }
  }, [ticking])
  return now
}
