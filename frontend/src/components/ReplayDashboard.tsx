import { useMemo } from 'react'
import type { Timeline } from '../api'
import { formatStartTime } from '../format'
import type { NamesBySlot } from '../hooks/usePlayerNames'
import { Dashboard } from './Dashboard'

interface ReplayDashboardProps {
  timeline: Timeline
  names: NamesBySlot
}

export function ReplayDashboard({ timeline, names }: ReplayDashboardProps) {
  const data = useMemo(
    () => ({
      ...timeline,
      players: timeline.players.map((player) => ({
        ...player,
        name: names.get(player.slot) ?? null,
      })),
    }),
    [timeline, names],
  )
  return (
    <Dashboard data={data} inProgress={false} builds>
      <p className="muted match-meta">
        Match {timeline.match_id} · started {formatStartTime(timeline.start_time)}
      </p>
      {timeline.leaver_count > 0 && (
        <p className="note">
          {timeline.leaver_count === 1 ? 'A player' : `${String(timeline.leaver_count)} players`}{' '}
          left this match. The model was trained without leaver matches, so read this curve with
          care.
        </p>
      )}
    </Dashboard>
  )
}
