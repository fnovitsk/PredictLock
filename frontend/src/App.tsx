import { useEffect, useState } from 'react'
import { fetchModel, type ModelInfo } from './api'
import { MatchForm } from './components/MatchForm'
import { MatchHeader } from './components/MatchHeader'
import { ProbabilityChart } from './components/ProbabilityChart'
import { ErrorMessage, StatusMessage } from './components/StatusMessage'
import { formatPercent } from './format'
import { useMatchIdFromUrl } from './hooks/useMatchIdFromUrl'
import { useTimeline, type TimelineState } from './hooks/useTimeline'

export function App() {
  const [matchId, setMatchId] = useMatchIdFromUrl()
  const timeline = useTimeline(matchId)
  const model = useModelInfo()

  return (
    <main className="page">
      <h1>PredictLock</h1>
      <MatchForm key={matchId ?? 'none'} initialMatchId={matchId} onSubmit={setMatchId} />
      <TimelineView state={timeline} />
      <footer className="muted">{model === null ? '' : modelSummary(model)}</footer>
    </main>
  )
}

function TimelineView({ state }: { state: TimelineState }) {
  switch (state.kind) {
    case 'idle':
      return (
        <StatusMessage
          title="Replay a finished match"
          text="Enter a match ID to see how the win probability moved between Hidden King and Archmother."
        />
      )
    case 'loading':
      return (
        <StatusMessage
          title="Loading the match…"
          text="The first time a match is opened it's fetched from deadlock-api, which takes a few seconds."
        />
      )
    case 'error':
      return <ErrorMessage error={state.error} />
    case 'ready':
      return (
        <>
          <MatchHeader timeline={state.timeline} />
          <ProbabilityChart timeline={state.timeline} />
        </>
      )
  }
}

function useModelInfo(): ModelInfo | null {
  const [model, setModel] = useState<ModelInfo | null>(null)
  useEffect(() => {
    const controller = new AbortController()
    fetchModel(controller.signal)
      .then(setModel)
      .catch(() => undefined)
    return () => {
      controller.abort()
    }
  }, [])
  return model
}

function modelSummary(model: ModelInfo): string {
  const scores = model.test_scores
  return `Model ${model.version} · test log loss ${scores.log_loss.toFixed(3)} · accuracy ${formatPercent(scores.accuracy)} on ${scores.matches.toLocaleString()} matches`
}
