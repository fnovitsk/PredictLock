import type { Timeline } from '../api'
import { formatClock, formatStartTime } from '../format'
import { TEAM_COLORS, TEAM_NAMES } from '../teams'

interface MatchHeaderProps {
  timeline: Timeline
}

export function MatchHeader({ timeline }: MatchHeaderProps) {
  const winner = timeline.winning_team
  return (
    <header className="match-header">
      <h2>
        {winner === null ? (
          'No winner recorded'
        ) : (
          <>
            <span style={{ color: TEAM_COLORS[winner] }}>{TEAM_NAMES[winner]}</span> won
          </>
        )}
        <span className="muted"> · {formatClock(timeline.duration_s)}</span>
      </h2>
      <p className="muted">
        Match {timeline.match_id} · started {formatStartTime(timeline.start_time)}
      </p>
      {timeline.leaver_count > 0 && (
        <p className="note">
          {timeline.leaver_count === 1 ? 'A player' : `${String(timeline.leaver_count)} players`}{' '}
          left this match. The model was trained without leaver matches, so read this curve with
          care.
        </p>
      )}
    </header>
  )
}
