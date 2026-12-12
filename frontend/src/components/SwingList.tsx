import { formatClock } from '../format'
import type { SwingSummary } from '../swings'
import { TEAM_COLORS, TEAM_NAMES } from '../teams'

interface SwingListProps {
  swings: SwingSummary[]
  active: number | null
  onFocus: (index: number | null) => void
}

export function SwingList({ swings, active, onFocus }: SwingListProps) {
  return (
    <aside className="swing-panel">
      <div className="chart-title">Biggest swings</div>
      {swings.length === 0 ? (
        <p className="muted swing-empty">No move of 10 points or more within 30 seconds.</p>
      ) : (
        <ol className="swing-list">
          {swings.map((swing, index) => (
            <li
              key={swing.start_s}
              className={index === active ? 'swing swing-active' : 'swing'}
              style={{ borderColor: TEAM_COLORS[swing.team] }}
              onMouseEnter={() => {
                onFocus(index)
              }}
              onMouseLeave={() => {
                onFocus(null)
              }}
            >
              <div className="swing-head">
                <b style={{ color: TEAM_COLORS[swing.team] }}>
                  <span className="swing-number" style={{ background: TEAM_COLORS[swing.team] }}>
                    {index + 1}
                  </span>
                  {TEAM_NAMES[swing.team]} +{swing.points}%
                </b>
                <span className="muted">
                  {formatClock(swing.start_s)}–{formatClock(swing.end_s)}
                </span>
              </div>
              <div className="swing-cause">{swing.cause}</div>
            </li>
          ))}
        </ol>
      )}
    </aside>
  )
}
