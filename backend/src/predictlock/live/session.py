import asyncio
import math
from collections.abc import AsyncGenerator, AsyncIterator, Callable, Coroutine
from contextlib import aclosing, asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any, Protocol

from predictlock.api_client.live import (
    InvalidLiveQueryError,
    LiveItem,
    LiveQuery,
    LiveRateLimitedError,
    LiveRequestError,
    LiveRow,
    LiveStreamDroppedError,
    LiveStreamError,
    NotInGameError,
    RelayWaiting,
)
from predictlock.features.vector import features_from_state
from predictlock.live.state import LiveStateBuilder
from predictlock.model.train import WinModel
from predictlock.replay.timeline import (
    GRID_STEP_S,
    ItemEvent,
    Kill,
    MidBossMarker,
    ObjectiveMarker,
    Player,
    PlayerSeries,
    Swing,
    TimelinePoint,
    match_swings,
)
from predictlock.teams import Team

FOLLOWER_QUERIES = (LiveQuery.PLAYERS, LiveQuery.OBJECTIVES, LiveQuery.EVENTS)


class LiveStreamSource(Protocol):
    def stream(self, match_id: int, query: LiveQuery) -> AsyncGenerator[LiveItem]: ...


class LiveStatus(StrEnum):
    CONNECTING = "connecting"
    WAITING_FOR_RELAY = "waiting_for_relay"
    LIVE = "live"
    RECONNECTING = "reconnecting"
    ENDED = "ended"
    FAILED = "failed"


class LiveFailureKind(StrEnum):
    NOT_LIVE = "not_live"
    NOT_STANDARD = "not_standard"
    RATE_LIMITED = "rate_limited"
    UPSTREAM = "upstream"


@dataclass(frozen=True)
class LiveFailure:
    kind: LiveFailureKind
    message: str


@dataclass(frozen=True)
class LiveSessionSettings:
    publish_interval_s: float = 1.0
    grace_s: float = 60.0
    settle_s: int = 10
    end_wait_s: float = 10.0
    backoff_s: tuple[float, ...] = (1.0, 2.0, 5.0, 10.0, 30.0)
    max_failures: int = 8


@dataclass(frozen=True)
class LiveUpdate:
    match_id: int
    model_version: str
    status: LiveStatus
    failure: LiveFailure | None
    winning_team: Team | None
    last_data_at: datetime | None
    points: list[TimelinePoint]
    objectives: list[ObjectiveMarker]
    mid_boss: list[MidBossMarker]
    players: list[Player]
    kills: list[Kill]
    series_times: list[int]
    player_series: list[PlayerSeries]
    item_events: list[ItemEvent]
    swings: list[Swing]


class LiveSubscription:
    def __init__(self, snapshot: LiveUpdate, queue: asyncio.Queue[LiveUpdate]) -> None:
        self.snapshot = snapshot
        self._queue = queue

    async def next(self) -> LiveUpdate:
        return await self._queue.get()


class _StreamStopped(Exception):
    pass


def _utc_now() -> datetime:
    return datetime.now(UTC)


class LiveSession:
    def __init__(
        self,
        match_id: int,
        source: LiveStreamSource,
        model: WinModel,
        model_version: str,
        settings: LiveSessionSettings | None = None,
        now: Callable[[], datetime] = _utc_now,
    ) -> None:
        self.match_id = match_id
        self.model_version = model_version
        self._source = source
        self._model = model
        self._settings = settings or LiveSessionSettings()
        self._now = now
        self._builder = LiveStateBuilder()
        self._points: dict[int, float] = {}
        self._objectives: list[ObjectiveMarker] = []
        self._mid_boss: list[MidBossMarker] = []
        self._sent_kills: list[Kill] = []
        self._sent_series_times: list[int] = []
        self._last_data_at: datetime | None = None
        self._terminal: LiveStatus | None = None
        self._failure: LiveFailure | None = None
        self._subscribers: set[asyncio.Queue[LiveUpdate]] = set()
        self._tasks: set[asyncio.Task[None]] = set()
        self._stop_task: asyncio.Task[None] | None = None
        self._started_queries: set[LiveQuery] = set()
        self._ended_queries: set[LiveQuery] = set()
        self._dropped: set[LiveQuery] = set()
        self._relay_waiting = False
        self._has_rows = False
        self._rate_limit_waited = False
        self._awaiting_resume = False
        self._resume_second: int | None = None
        self._end_seen_at: float | None = None
        self._last_published: tuple[Any, ...] | None = None

    @property
    def status(self) -> LiveStatus:
        if self._terminal is not None:
            return self._terminal
        if self._dropped or self._awaiting_resume:
            return LiveStatus.RECONNECTING
        if self._points:
            return LiveStatus.LIVE
        return LiveStatus.WAITING_FOR_RELAY if self._relay_waiting else LiveStatus.CONNECTING

    @property
    def failure(self) -> LiveFailure | None:
        return self._failure

    @property
    def finished(self) -> bool:
        return self._terminal is not None

    @property
    def running(self) -> bool:
        return bool(self._tasks)

    @asynccontextmanager
    async def subscribe(self) -> AsyncIterator[LiveSubscription]:
        queue: asyncio.Queue[LiveUpdate] = asyncio.Queue()
        self._subscribers.add(queue)
        self._cancel_stop()
        self._start()
        try:
            yield LiveSubscription(self._snapshot(), queue)
        finally:
            self._subscribers.discard(queue)
            if not self._subscribers:
                self._schedule_stop()

    async def close(self) -> None:
        self._cancel_stop()
        tasks = list(self._tasks)
        self._halt()
        await asyncio.gather(*tasks, return_exceptions=True)

    def _start(self) -> None:
        if self._tasks or self.finished:
            return
        self._awaiting_resume = bool(self._points)
        self._resume_second = None
        self._started_queries.clear()
        self._ended_queries.clear()
        self._dropped.clear()
        self._spawn(self._run_publisher())
        self._start_stream(LiveQuery.RULES)

    def _start_stream(self, query: LiveQuery) -> None:
        self._started_queries.add(query)
        self._spawn(self._run_stream(query))

    def _spawn(self, coroutine: Coroutine[Any, Any, None]) -> None:
        task = asyncio.create_task(coroutine)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    def _halt(self) -> None:
        current = asyncio.current_task()
        for task in list(self._tasks):
            if task is not current:
                task.cancel()

    def _schedule_stop(self) -> None:
        if self._tasks and not self.finished:
            self._stop_task = asyncio.create_task(self._stop_after_grace())

    def _cancel_stop(self) -> None:
        if self._stop_task is not None:
            self._stop_task.cancel()
            self._stop_task = None

    async def _stop_after_grace(self) -> None:
        await asyncio.sleep(self._settings.grace_s)
        self._halt()

    async def _run_stream(self, query: LiveQuery) -> None:
        failures = 0
        while True:
            try:
                async with aclosing(self._source.stream(self.match_id, query)) as items:
                    async for item in items:
                        if isinstance(item, LiveRow):
                            failures = 0
                        self._handle(query, item)
                self._stream_ended(query)
                return
            except _StreamStopped:
                return
            except NotInGameError:
                self._not_in_game(query)
                return
            except LiveRateLimitedError as error:
                if self._rate_limit_waited:
                    self._fail(LiveFailureKind.RATE_LIMITED, _rate_limited_message())
                    return
                self._rate_limit_waited = True
                await asyncio.sleep(error.retry_after_s)
            except InvalidLiveQueryError as error:
                self._fail(LiveFailureKind.UPSTREAM, self._upstream_message(error))
                return
            except (LiveStreamDroppedError, LiveRequestError) as error:
                failures += 1
                if failures > self._settings.max_failures or self._failed_before_rows(error):
                    self._fail(LiveFailureKind.UPSTREAM, self._upstream_message(error))
                    return
                self._dropped.add(query)
                await asyncio.sleep(self._backoff(failures))

    def _failed_before_rows(self, error: LiveStreamError) -> bool:
        return isinstance(error, LiveRequestError) and not self._has_rows

    def _handle(self, query: LiveQuery, item: LiveItem) -> None:
        if self.finished:
            raise _StreamStopped
        if isinstance(item, RelayWaiting):
            self._relay_waiting = True
            return
        self._relay_waiting = False
        self._has_rows = True
        self._dropped.discard(query)
        self._last_data_at = self._now()
        self._builder.add(item)
        if query is LiveQuery.RULES:
            self._after_rules_row()
        elif query is LiveQuery.PLAYERS and self._awaiting_resume:
            self._resume_at(item)

    def _after_rules_row(self) -> None:
        if self._builder.street_brawl:
            self._fail(LiveFailureKind.NOT_STANDARD, self._street_brawl_message())
            raise _StreamStopped
        for query in FOLLOWER_QUERIES:
            if query not in self._started_queries:
                self._start_stream(query)

    def _resume_at(self, row: LiveRow) -> None:
        self._awaiting_resume = False
        if self._builder.clock.ready:
            self._resume_second = math.ceil(self._builder.clock.match_time_s(row.tick))

    def _stream_ended(self, query: LiveQuery) -> None:
        self._ended_queries.add(query)

    def _not_in_game(self, query: LiveQuery) -> None:
        if self._has_rows:
            self._stream_ended(query)
        else:
            self._fail(LiveFailureKind.NOT_LIVE, self._not_live_message())

    def _fail(self, kind: LiveFailureKind, message: str) -> None:
        if self.finished:
            return
        self._terminal = LiveStatus.FAILED
        self._failure = LiveFailure(kind=kind, message=message)
        self._publish([])
        self._halt()

    def _backoff(self, failures: int) -> float:
        steps = self._settings.backoff_s
        return steps[min(failures, len(steps)) - 1]

    async def _run_publisher(self) -> None:
        while not self.finished:
            await asyncio.sleep(self._settings.publish_interval_s)
            self._publish(self._advance_points())
            if self._end_due():
                self._terminal = LiveStatus.ENDED
                self._publish([])
                self._halt()

    def _end_due(self) -> bool:
        if self._started_queries and self._ended_queries >= self._started_queries:
            return True
        end = self._builder.end_second()
        if end is None:
            return False
        loop_time = asyncio.get_running_loop().time()
        if self._end_seen_at is None:
            self._end_seen_at = loop_time
        latest = self._builder.latest_second()
        caught_up = latest is not None and latest >= end
        return caught_up or loop_time - self._end_seen_at >= self._settings.end_wait_s

    def _advance_points(self) -> list[int]:
        builder = self._builder
        first, latest = builder.first_second(), builder.latest_second()
        if not builder.ready or first is None or latest is None:
            return []
        end = builder.end_second()
        if end is not None:
            latest = min(latest, end)
        next_second = max(self._points) + 1 if self._points else first
        start = next_second - self._settings.settle_s
        changed_marker = self._refresh_markers()
        if changed_marker is not None:
            start = min(start, changed_marker)
        settled = [second for second in range(max(start, first), next_second) if second in self._points]
        new_from = max(next_second, self._resume_second or next_second)
        if new_from <= latest:
            self._resume_second = None
        seconds = settled + list(range(new_from, latest + 1))
        return self._score(seconds) if seconds else []

    def _refresh_markers(self) -> int | None:
        objectives = self._builder.objective_markers()
        mid_boss = self._builder.mid_boss_markers()
        changed = [marker.time_s for marker in set(objectives) ^ set(self._objectives)]
        changed += [marker.time_s for marker in set(mid_boss) ^ set(self._mid_boss)]
        self._objectives, self._mid_boss = objectives, mid_boss
        return min(changed, default=None)

    def _score(self, seconds: list[int]) -> list[int]:
        states = self._builder.states(seconds)
        probabilities = self._model.predict_p_hidden_king_win(features_from_state(states))
        changed = []
        for second, probability in zip(seconds, probabilities, strict=True):
            if self._points.get(second) != float(probability):
                self._points[second] = float(probability)
                changed.append(second)
        return changed

    def _publish(self, seconds: list[int]) -> None:
        kills, series_times = self._new_kills(), self._new_series_times()
        self._sent_kills += kills
        self._sent_series_times += series_times
        update = self._update(seconds, kills, series_times)
        key = (
            update.status,
            update.failure,
            update.winning_team,
            update.last_data_at,
            tuple(update.objectives),
            tuple(update.mid_boss),
            tuple(update.players),
        )
        if not seconds and not kills and not series_times and key == self._last_published:
            return
        self._last_published = key
        for queue in self._subscribers:
            queue.put_nowait(update)

    def _snapshot(self) -> LiveUpdate:
        return self._update(sorted(self._points), self._sent_kills, self._sent_series_times)

    def _new_kills(self) -> list[Kill]:
        sent = set(self._sent_kills)
        return [kill for kill in self._builder.kills() if kill not in sent]

    def _new_series_times(self) -> list[int]:
        if not self._points:
            return []
        ended = self._terminal is LiveStatus.ENDED
        limit = max(self._points) if ended else max(self._points) - self._settings.settle_s
        last = self._sent_series_times[-1] if self._sent_series_times else None
        start = last + GRID_STEP_S - last % GRID_STEP_S if last is not None else _grid_ceil(min(self._points))
        times = list(range(start, limit + 1, GRID_STEP_S))
        if ended and (times[-1] if times else last) != limit:
            times.append(limit)
        return times

    def _update(self, seconds: list[int], kills: list[Kill], series_times: list[int]) -> LiveUpdate:
        points = [
            TimelinePoint(time_s=second, p_hidden_king_win=probability)
            for second, probability in sorted(self._points.items())
        ]
        players = self._builder.players()
        return LiveUpdate(
            match_id=self.match_id,
            model_version=self.model_version,
            status=self.status,
            failure=self._failure,
            winning_team=self._builder.winning_team,
            last_data_at=self._last_data_at,
            points=[TimelinePoint(time_s=second, p_hidden_king_win=self._points[second]) for second in seconds],
            objectives=list(self._objectives),
            mid_boss=list(self._mid_boss),
            players=players,
            kills=list(kills),
            series_times=list(series_times),
            player_series=self._builder.player_series(series_times) if series_times else [],
            item_events=[],
            swings=match_swings(points, self._sent_kills, players, self._objectives, self._mid_boss),
        )

    def _not_live_message(self) -> str:
        return (
            f"Match {self.match_id} isn't being played right now. Check the ID, "
            "or open it as a replay once its full data appears."
        )

    def _street_brawl_message(self) -> str:
        return f"Match {self.match_id} is a Street Brawl match. Only standard 6v6 matches can be followed live."

    def _upstream_message(self, error: Exception) -> str:
        return f"deadlock-api's live stream for match {self.match_id} failed: {error}"


def _grid_ceil(second: int) -> int:
    return math.ceil(second / GRID_STEP_S) * GRID_STEP_S


def _rate_limited_message() -> str:
    return (
        "deadlock-api is limiting live matches from this computer (6 new matches an hour). "
        "Try again in a while, or follow a match already open here."
    )


class LiveSessionRegistry:
    def __init__(
        self,
        source: LiveStreamSource,
        model: WinModel,
        model_version: str,
        settings: LiveSessionSettings | None = None,
        now: Callable[[], datetime] = _utc_now,
    ) -> None:
        self._source = source
        self._model = model
        self._model_version = model_version
        self._settings = settings
        self._now = now
        self._sessions: dict[int, LiveSession] = {}

    def get(self, match_id: int) -> LiveSession:
        session = self._sessions.get(match_id)
        if session is None or session.status is LiveStatus.FAILED:
            session = LiveSession(match_id, self._source, self._model, self._model_version, self._settings, self._now)
            self._sessions[match_id] = session
        return session

    async def close(self) -> None:
        await asyncio.gather(*(session.close() for session in self._sessions.values()))
