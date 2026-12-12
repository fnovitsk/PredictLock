import { useCallback, useEffect, useMemo, useState } from 'react'
import { fetchModel, type ApiError, type ModelInfo, type Timeline } from './api'
import type { ChartData } from './charts/probabilityOption'
import { LiveHeader } from './components/LiveHeader'
import { MatchForm } from './components/MatchForm'
import { MatchHeader } from './components/MatchHeader'
import { PlayerStatsChart } from './components/PlayerStatsChart'
import { ProbabilityChart } from './components/ProbabilityChart'
import { SoulsLeadChart } from './components/SoulsLeadChart'
import { SwingList } from './components/SwingList'
import { ErrorMessage, StatusMessage } from './components/StatusMessage'
import { formatPercent } from './format'
import { useHeroes } from './hooks/useHeroes'
import { useLiveCheck, type LiveCheckState } from './hooks/useLiveCheck'
import { useLiveTimeline, type LiveState, type LiveTimeline } from './hooks/useLiveTimeline'
import { useMatchRoute } from './hooks/useMatchRoute'
import { usePlayerToggles } from './hooks/usePlayerToggles'
import { useTimeline, type TimelineState } from './hooks/useTimeline'
import { playerColors } from './playerColors'
import { summarizeSwing, swingAt } from './swings'

const LIVE_GAP_S = 5
const MIN_LIVE_AXIS_S = 60

export function App() {
  const [route, navigate] = useMatchRoute()
  const replayId = route !== null && !route.live ? route.matchId : null
  const liveId = route?.live === true ? route.matchId : null
  const timeline = useTimeline(replayId)
  const checkId =
    timeline.kind === 'error' && timeline.error.code === 'not_available' ? replayId : null
  const showLive = useCallback(
    (matchId: number) => {
      navigate({ matchId, live: true }, true)
    },
    [navigate],
  )
  const check = useLiveCheck(checkId, showLive)
  const live = useLiveTimeline(liveId)
  const model = useModelInfo()

  return (
    <main className="page">
      <h1>PredictLock</h1>
      <MatchForm
        key={route === null ? 'none' : `${String(route.live)}-${String(route.matchId)}`}
        initialMatchId={route?.matchId ?? null}
        onSubmit={(matchId) => {
          navigate({ matchId, live: false })
        }}
      />
      {route === null && (
        <StatusMessage
          title="Replay or follow a match"
          text="Enter a match ID to see how the win probability moves between Hidden King and Archmother. A finished match opens as a replay, and a match being played opens live."
        />
      )}
      {route?.live === true && (
        <LiveView
          state={live}
          onOpenReplay={() => {
            navigate({ matchId: route.matchId, live: false })
          }}
        />
      )}
      {route?.live === false && (
        <ReplayView
          state={timeline}
          check={check}
          onShowLive={() => {
            navigate({ matchId: route.matchId, live: true })
          }}
        />
      )}
      <footer className="muted">{model === null ? '' : modelSummary(model)}</footer>
    </main>
  )
}

interface ReplayViewProps {
  state: TimelineState
  check: LiveCheckState
  onShowLive: () => void
}

function ReplayView({ state, check, onShowLive }: ReplayViewProps) {
  switch (state.kind) {
    case 'idle':
      return null
    case 'loading':
      return (
        <StatusMessage
          title="Loading the match…"
          text="The first time a match is opened it's fetched from deadlock-api, which takes a few seconds."
        />
      )
    case 'error':
      return state.error.code === 'not_available' ? (
        <LiveCheckView check={check} replayError={state.error} onShowLive={onShowLive} />
      ) : (
        <ErrorMessage error={state.error} />
      )
    case 'ready':
      return <ReplayDashboard key={state.timeline.match_id} timeline={state.timeline} />
  }
}

function ReplayDashboard({ timeline }: { timeline: Timeline }) {
  const heroes = useHeroes()
  const toggles = usePlayerToggles()
  const kills = useMemo(
    () => ({ kills: timeline.kills, players: timeline.players, heroes }),
    [timeline, heroes],
  )
  const colors = useMemo(() => playerColors(timeline.players), [timeline])
  const swings = useMemo(() => timeline.swings.map(summarizeSwing), [timeline])
  const [hoverTime, setHoverTime] = useState<number | null>(null)
  const [focusedSwing, setFocusedSwing] = useState<number | null>(null)
  const focused = focusedSwing === null ? undefined : swings[focusedSwing]
  return (
    <>
      <MatchHeader timeline={timeline} heroes={heroes} colors={colors} toggles={toggles} />
      <div className="dashboard-top">
        <div className="dashboard-charts">
          <ProbabilityChart
            timeline={timeline}
            kills={kills}
            swings={swings}
            focusTime={focused === undefined ? null : (focused.start_s + focused.end_s) / 2}
            onAxisTime={setHoverTime}
          />
          <SoulsLeadChart data={timeline} />
        </div>
        <SwingList
          swings={swings}
          active={focusedSwing ?? (hoverTime === null ? null : swingAt(swings, hoverTime))}
          onFocus={setFocusedSwing}
        />
      </div>
      <PlayerStatsChart timeline={timeline} heroes={heroes} colors={colors} toggles={toggles} />
    </>
  )
}

interface LiveCheckViewProps {
  check: LiveCheckState
  replayError: ApiError
  onShowLive: () => void
}

function LiveCheckView({ check, replayError, onShowLive }: LiveCheckViewProps) {
  if (check.kind === 'ended') {
    return (
      <>
        <ErrorMessage error={replayError} />
        <p className="replay-offer">
          <button type="button" onClick={onShowLive}>
            Show the live curve
          </button>{' '}
          <span className="muted">This match was followed live here and has ended.</span>
        </p>
      </>
    )
  }
  if (check.kind === 'error') {
    return <ErrorMessage error={check.error.code === 'not_live' ? replayError : check.error} />
  }
  return (
    <StatusMessage
      title="Checking whether the match is live…"
      text="It isn't available as a replay yet, so the backend is looking for it among the matches being played. This can take up to 20 seconds."
    />
  )
}

function LiveView({ state, onOpenReplay }: { state: LiveState; onOpenReplay: () => void }) {
  switch (state.kind) {
    case 'idle':
      return null
    case 'connecting':
      return <StatusMessage title="Connecting to the live match…" text={WAITING_TEXT} />
    case 'error':
      return <ErrorMessage error={state.error} />
    case 'live':
      return (
        <>
          <LiveHeader live={state.live} connected={state.connected} onOpenReplay={onOpenReplay} />
          {state.live.points.length > 0 ? (
            <ProbabilityChart timeline={liveChartData(state.live)} />
          ) : (
            <StatusMessage title={waitingTitle(state.live)} text={WAITING_TEXT} />
          )}
        </>
      )
  }
}

const WAITING_TEXT =
  'The chart appears a few seconds after the first data arrives. A new match only starts streaming about five minutes in.'

function waitingTitle(live: LiveTimeline): string {
  return live.status === 'waiting_for_relay'
    ? 'Waiting for the broadcast relay…'
    : 'Waiting for the first data…'
}

function liveChartData(live: LiveTimeline): ChartData {
  const times = [...live.points, ...live.objectives, ...live.mid_boss].map((item) => item.time_s)
  return {
    duration_s: Math.max(MIN_LIVE_AXIS_S, ...times),
    points: live.points,
    objectives: live.objectives,
    mid_boss: live.mid_boss,
    gapAfterS: LIVE_GAP_S,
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
