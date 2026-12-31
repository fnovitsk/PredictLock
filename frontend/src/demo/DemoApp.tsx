import { ReplayDashboard } from '../components/ReplayDashboard'
import { ErrorMessage, StatusMessage } from '../components/StatusMessage'
import { useMatchRoute } from '../hooks/useMatchRoute'
import { NO_NAMES } from '../hooks/usePlayerNames'
import { useTimeline } from '../hooks/useTimeline'
import { FEATURED_MATCHES } from './featured'
import { Landing } from './Landing'
import { DATA_SOURCE_URL, REPOSITORY_URL } from './links'

export function DemoApp() {
  const [route] = useMatchRoute()
  const featured = FEATURED_MATCHES.find(
    (match) => route?.live === false && match.matchId === route.matchId,
  )
  return (
    <main className="page">
      <h1>
        <a href={import.meta.env.BASE_URL}>PredictLock</a>
      </h1>
      {featured === undefined ? (
        <Landing />
      ) : (
        <>
          <p className="demo-nav">
            <a href={import.meta.env.BASE_URL}>← All matches</a>
            <strong>{featured.title}</strong>
            <span className="muted">{featured.story}</span>
          </p>
          <FeaturedReplay matchId={featured.matchId} />
        </>
      )}
      <footer className="muted">
        Match data from <a href={DATA_SOURCE_URL}>deadlock-api</a>. Hero, item and objective art
        belongs to Valve. This project isn&apos;t affiliated with or endorsed by Valve.{' '}
        <a href={REPOSITORY_URL}>Source code</a>
      </footer>
    </main>
  )
}

function FeaturedReplay({ matchId }: { matchId: number }) {
  const state = useTimeline(matchId)
  switch (state.kind) {
    case 'idle':
    case 'loading':
      return <StatusMessage title="Loading the match…" text="This takes a moment." />
    case 'error':
      return <ErrorMessage error={state.error} />
    case 'ready':
      return <ReplayDashboard timeline={state.timeline} names={NO_NAMES} />
  }
}
