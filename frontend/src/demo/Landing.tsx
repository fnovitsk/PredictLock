import { TEAM_COLORS, TEAM_NAMES } from '../teams'
import { FEATURED_MATCHES, type FeaturedMatch } from './featured'
import { REPOSITORY_URL } from './links'

const RESULTS = [
  { value: '10,000+', label: 'matches used to build and test the model' },
  { value: '69.7%', label: 'of moments called correctly in 1,506 held-out matches' },
  { value: '0.548', label: 'log loss, against 0.582 for a souls-lead baseline (lower is better)' },
]

export function Landing() {
  return (
    <>
      <section className="intro">
        <p className="intro-lead">
          PredictLock estimates each team&apos;s chance of winning a Deadlock match at every moment,
          and shows what moved the odds.
        </p>
        <p className="muted">
          Deadlock is Valve&apos;s 6v6 game. Teams earn souls, take objectives and push to destroy
          the enemy base. You don&apos;t need to know the game to follow the charts.
        </p>
        <ul className="results">
          {RESULTS.map((result) => (
            <li key={result.value}>
              <strong>{result.value}</strong>
              <span className="muted">{result.label}</span>
            </li>
          ))}
        </ul>
      </section>
      <section>
        <h2>Open a match</h2>
        <p className="muted">
          Six real matches, picked for their drama. Most matches are more predictable than these.
        </p>
        <ul className="featured">
          {FEATURED_MATCHES.map((match) => (
            <FeaturedCard key={match.matchId} match={match} />
          ))}
        </ul>
      </section>
      <section>
        <h2>How it works</h2>
        <ul className="how-it-works">
          <li>
            <strong>Data:</strong> a Python pipeline downloads match data from the community
            deadlock-api and turns it into snapshots of both teams over time.
          </li>
          <li>
            <strong>Model:</strong> logistic regression on the game time and the differences between
            the teams, such as souls, kills, levels and objectives. It was tested on newer matches
            than it was trained on, and it tied a calibrated LightGBM model.
          </li>
          <li>
            <strong>App:</strong> a FastAPI backend and a React and TypeScript dashboard. The full
            app also replays any finished match and follows live ones.
          </li>
        </ul>
        <p>
          <a href={REPOSITORY_URL}>See the code on GitHub</a>
        </p>
      </section>
    </>
  )
}

function FeaturedCard({ match }: { match: FeaturedMatch }) {
  return (
    <li>
      <a
        className="featured-card"
        href={`?match=${String(match.matchId)}`}
        style={{ borderLeftColor: TEAM_COLORS[match.winner] }}
      >
        <strong>{match.title}</strong>
        <span>{match.story}</span>
        <span className="muted">
          {TEAM_NAMES[match.winner]} won · {match.length}
        </span>
      </a>
    </li>
  )
}
