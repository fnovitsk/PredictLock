import asyncio
from collections.abc import AsyncGenerator, Callable, Coroutine
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import pandas as pd

from predictlock.api_client import ApiSettings
from predictlock.api_client.live import (
    LIVE_QUERIES,
    LiveItem,
    LiveQuery,
    LiveRateLimitedError,
    LiveRow,
    LiveStreamClient,
    LiveStreamDroppedError,
    NotInGameError,
    RelayWaiting,
)
from predictlock.features.state import StateField
from predictlock.features.vector import diff_feature
from predictlock.live.session import (
    LiveFailureKind,
    LiveSession,
    LiveSessionRegistry,
    LiveSessionSettings,
    LiveStatus,
    LiveSubscription,
    LiveUpdate,
)
from predictlock.model.train import ConstantModel, ModelKind
from test_live_state import AM, HK, event, full_objectives, pawn, player, rules, tick_at

MATCH_ID = 146254641
FIXTURE_DIR = Path(__file__).parent / "fixtures" / "live_146254641"
FAST = LiveSessionSettings(
    publish_interval_s=0.01, grace_s=0.05, settle_s=10, end_wait_s=0.05, backoff_s=(0.01,), max_failures=2
)


class Hold:
    pass


HOLD = Hold()
Step = LiveItem | BaseException | asyncio.Event | asyncio.Queue | Hold


class FakeSource:
    def __init__(self, connections: dict[LiveQuery, list[list[Step]]]) -> None:
        self.connections = {query: list(steps) for query, steps in connections.items()}
        self.calls: list[LiveQuery] = []

    def count(self, query: LiveQuery) -> int:
        return self.calls.count(query)

    async def stream(self, match_id: int, query: LiveQuery) -> AsyncGenerator[LiveItem]:
        self.calls.append(query)
        waiting = self.connections.get(query, [])
        for step in waiting.pop(0) if waiting else [HOLD]:
            if isinstance(step, Hold):
                await asyncio.Event().wait()
            elif isinstance(step, BaseException):
                raise step
            elif isinstance(step, asyncio.Event):
                await step.wait()
            elif isinstance(step, asyncio.Queue):
                while True:
                    yield await step.get()
            else:
                yield step


@dataclass(frozen=True)
class ClaimsModel:
    kind: ModelKind = ModelKind.CONSTANT

    def predict_p_hidden_king_win(self, features: pd.DataFrame) -> np.ndarray:
        return 0.5 + 0.1 * features[diff_feature(StateField.MID_BOSS_CLAIMS)].to_numpy()


def players(first: int, last: int) -> list[LiveRow]:
    return [
        row
        for second in range(first, last + 1)
        for row in (player(tick_at(second), 1, HK), player(tick_at(second), 2, AM))
    ]


def match(
    first: int = 100,
    last: int = 110,
    events: list[Step] | None = None,
    rules_rows: list[LiveRow] | None = None,
    hold: bool = True,
) -> dict[LiveQuery, list[list[Step]]]:
    tail: list[Step] = [HOLD] if hold else []
    return {
        LiveQuery.RULES: [[*(rules_rows or [rules(tick_at(first))]), *tail]],
        LiveQuery.OBJECTIVES: [[*full_objectives(tick_at(first)), *tail]],
        LiveQuery.PLAYERS: [[*players(first, last), *tail]],
        LiveQuery.EVENTS: [[*(events or []), *tail]],
    }


def session_for(source: Any, model: Any = None, settings: LiveSessionSettings = FAST) -> LiveSession:
    return LiveSession(MATCH_ID, source, model or ConstantModel(0.6), "v-test", settings)


def run(scenario: Callable[[], Coroutine[Any, Any, None]]) -> None:
    asyncio.run(asyncio.wait_for(scenario(), timeout=10))


async def wait_until(condition: Callable[[], bool]) -> None:
    while not condition():
        await asyncio.sleep(0.005)


async def next_until(subscription: LiveSubscription, predicate: Callable[[LiveUpdate], bool]) -> LiveUpdate:
    while True:
        update = await subscription.next()
        if predicate(update):
            return update


def times(update: LiveUpdate) -> list[int]:
    return [point.time_s for point in update.points]


def test_opens_the_rules_query_first_and_the_others_after_its_first_row() -> None:
    async def scenario() -> None:
        gate = asyncio.Event()
        connections = match()
        connections[LiveQuery.RULES] = [[gate, rules(tick_at(100)), HOLD]]
        source = FakeSource(connections)
        session = session_for(source)
        async with session.subscribe():
            await asyncio.sleep(0.05)
            assert source.calls == [LiveQuery.RULES]
            gate.set()
            await wait_until(lambda: len(source.calls) == 4)
        assert source.calls[0] is LiveQuery.RULES
        await session.close()

    run(scenario)


def test_publishes_a_point_per_second_and_goes_live() -> None:
    async def scenario() -> None:
        session = session_for(FakeSource(match()))
        async with session.subscribe() as subscription:
            assert subscription.snapshot.status is LiveStatus.CONNECTING
            update = await next_until(subscription, lambda u: times(u)[-1:] == [109])
            assert update.status is LiveStatus.LIVE
            assert update.model_version == "v-test"
            assert update.last_data_at is not None
        await session.close()

    run(scenario)


def test_a_second_subscriber_shares_the_streams_and_gets_every_point() -> None:
    async def scenario() -> None:
        source = FakeSource(match())
        session = session_for(source)
        async with session.subscribe() as first:
            await next_until(first, lambda u: times(u)[-1:] == [109])
            async with session.subscribe() as second:
                assert times(second.snapshot) == list(range(100, 110))
                assert all(point.p_hidden_king_win == 0.6 for point in second.snapshot.points)
        assert len(source.calls) == 4
        await session.close()

    run(scenario)


def test_waits_for_the_relay() -> None:
    async def scenario() -> None:
        source = FakeSource({LiveQuery.RULES: [[RelayWaiting("Broadcast relay not ready"), HOLD]]})
        session = session_for(source)
        async with session.subscribe() as subscription:
            await next_until(subscription, lambda u: u.status is LiveStatus.WAITING_FOR_RELAY)
        assert source.calls == [LiveQuery.RULES]
        await session.close()

    run(scenario)


def test_a_match_not_in_game_fails_as_not_live() -> None:
    async def scenario() -> None:
        source = FakeSource({LiveQuery.RULES: [[NotInGameError(MATCH_ID)]]})
        session = session_for(source)
        async with session.subscribe() as subscription:
            update = await next_until(subscription, lambda u: u.status is LiveStatus.FAILED)
        assert update.failure is not None and update.failure.kind is LiveFailureKind.NOT_LIVE
        assert source.calls == [LiveQuery.RULES]

    run(scenario)


def test_street_brawl_fails_before_the_other_queries_open() -> None:
    async def scenario() -> None:
        source = FakeSource(match(rules_rows=[rules(tick_at(100), street_brawl_state=2)]))
        session = session_for(source)
        async with session.subscribe() as subscription:
            update = await next_until(subscription, lambda u: u.status is LiveStatus.FAILED)
        assert update.failure is not None and update.failure.kind is LiveFailureKind.NOT_STANDARD
        assert source.calls == [LiveQuery.RULES]

    run(scenario)


def test_waits_out_a_rate_limit_once_then_connects() -> None:
    async def scenario() -> None:
        connections = match()
        connections[LiveQuery.RULES].insert(0, [LiveRateLimitedError(0.02)])
        source = FakeSource(connections)
        session = session_for(source)
        async with session.subscribe() as subscription:
            await next_until(subscription, lambda u: u.status is LiveStatus.LIVE)
        assert source.count(LiveQuery.RULES) == 2
        await session.close()

    run(scenario)


def test_a_second_rate_limit_fails_without_polling() -> None:
    async def scenario() -> None:
        limited = [[LiveRateLimitedError(0.01)] for _ in range(5)]
        source = FakeSource({LiveQuery.RULES: limited})
        session = session_for(source)
        async with session.subscribe() as subscription:
            update = await next_until(subscription, lambda u: u.status is LiveStatus.FAILED)
            await asyncio.sleep(0.05)
        assert update.failure is not None and update.failure.kind is LiveFailureKind.RATE_LIMITED
        assert source.count(LiveQuery.RULES) == 2

    run(scenario)


def test_reconnects_a_dropped_stream_and_continues() -> None:
    async def scenario() -> None:
        connections = match(last=105)
        connections[LiveQuery.PLAYERS] = [
            [*players(100, 105), LiveStreamDroppedError("lost")],
            [*players(103, 110), HOLD],
        ]
        source = FakeSource(connections)
        session = session_for(source, settings=replace(FAST, backoff_s=(0.2,)))
        async with session.subscribe() as subscription:
            await next_until(subscription, lambda u: u.status is LiveStatus.RECONNECTING)
            update = await next_until(subscription, lambda u: times(u)[-1:] == [109])
            assert update.status is LiveStatus.LIVE
            async with session.subscribe() as second:
                assert times(second.snapshot) == list(range(100, 110))
        assert source.count(LiveQuery.PLAYERS) == 2
        await session.close()

    run(scenario)


def test_too_many_failed_reconnects_fail_as_upstream() -> None:
    async def scenario() -> None:
        connections = match()
        connections[LiveQuery.PLAYERS] = [[LiveStreamDroppedError("lost")] for _ in range(5)]
        source = FakeSource(connections)
        session = session_for(source)
        async with session.subscribe() as subscription:
            update = await next_until(subscription, lambda u: u.status is LiveStatus.FAILED)
        assert update.failure is not None and update.failure.kind is LiveFailureKind.UPSTREAM
        assert source.count(LiveQuery.PLAYERS) == FAST.max_failures + 1

    run(scenario)


def test_game_over_ends_the_session_with_the_winner() -> None:
    async def scenario() -> None:
        source = FakeSource(match(last=112, events=[event(tick_at(108), "game_over", team=AM)]))
        session = session_for(source)
        async with session.subscribe() as subscription:
            final = await next_until(subscription, lambda u: u.status is LiveStatus.ENDED)
            assert final.winning_team is AM
            assert final.objectives[-1].objective == "Core"
            await wait_until(lambda: not session.running)
            async with session.subscribe() as late:
                assert times(late.snapshot) == list(range(100, 109))
                assert late.snapshot.status is LiveStatus.ENDED
        assert len(source.calls) == 4

    run(scenario)


def test_ends_without_a_winner_when_every_stream_ends() -> None:
    async def scenario() -> None:
        session = session_for(FakeSource(match(hold=False)))
        async with session.subscribe() as subscription:
            final = await next_until(subscription, lambda u: u.status is LiveStatus.ENDED)
        assert final.winning_team is None

    run(scenario)


def test_a_late_mid_boss_claim_rescores_the_seconds_since_the_kill() -> None:
    async def scenario() -> None:
        feed: asyncio.Queue[LiveItem] = asyncio.Queue()
        session = session_for(FakeSource(match(last=131, events=[feed])), model=ClaimsModel())
        async with session.subscribe() as subscription:
            await next_until(subscription, lambda u: times(u)[-1:] == [130])
            feed.put_nowait(event(tick_at(105), "boss_killed", team=None, objective_class=8))
            feed.put_nowait(event(tick_at(118), "rejuv_status", team=AM, rejuv_event=4, killer_team=HK))
            update = await next_until(subscription, lambda u: bool(u.mid_boss) and bool(u.points))
        assert times(update) == list(range(105, 131))
        assert all(point.p_hidden_king_win < 0.5 for point in update.points)
        assert (update.mid_boss[0].time_s, update.mid_boss[0].team_claimed) == (105, AM)
        await session.close()

    run(scenario)


def test_stops_after_the_grace_period_and_resumes_with_a_gap() -> None:
    async def scenario() -> None:
        connections = match()
        connections[LiveQuery.RULES].append([rules(tick_at(200)), HOLD])
        connections[LiveQuery.OBJECTIVES].append([*full_objectives(tick_at(200)), HOLD])
        connections[LiveQuery.PLAYERS].append([*players(200, 205), HOLD])
        source = FakeSource(connections)
        session = session_for(source)
        async with session.subscribe() as subscription:
            await next_until(subscription, lambda u: times(u)[-1:] == [109])
        await wait_until(lambda: not session.running)
        async with session.subscribe() as subscription:
            assert subscription.snapshot.status is LiveStatus.RECONNECTING
            assert times(subscription.snapshot) == list(range(100, 110))
            await next_until(subscription, lambda u: times(u)[-1:] == [204])
            async with session.subscribe() as second:
                assert times(second.snapshot) == [*range(100, 110), *range(200, 205)]
        assert source.count(LiveQuery.RULES) == 2
        await session.close()

    run(scenario)


def test_a_new_subscriber_within_the_grace_period_keeps_the_streams() -> None:
    async def scenario() -> None:
        source = FakeSource(match())
        session = session_for(source, settings=replace(FAST, grace_s=0.2))
        async with session.subscribe() as subscription:
            await next_until(subscription, lambda u: u.status is LiveStatus.LIVE)
        await asyncio.sleep(0.05)
        async with session.subscribe():
            await asyncio.sleep(0.3)
            assert session.running
        assert len(source.calls) == 4
        await session.close()

    run(scenario)


def test_registry_shares_a_session_per_match_and_replaces_failed_ones() -> None:
    async def scenario() -> None:
        source = FakeSource({LiveQuery.RULES: [[NotInGameError(MATCH_ID)]]})
        registry = LiveSessionRegistry(source, ConstantModel(), "v-test", FAST)
        session = registry.get(MATCH_ID)
        assert registry.get(MATCH_ID) is session
        assert registry.get(MATCH_ID + 1) is not session
        async with session.subscribe() as subscription:
            await next_until(subscription, lambda u: u.status is LiveStatus.FAILED)
        assert registry.get(MATCH_ID) is not session
        await registry.close()

    run(scenario)


def test_recorded_match_runs_through_the_live_client() -> None:
    by_text = {text: query for query, text in LIVE_QUERIES.items()}

    def respond(request: httpx.Request) -> httpx.Response:
        query = by_text[request.url.params["query"]]
        return httpx.Response(200, content=(FIXTURE_DIR / f"{query}.sse").read_bytes())

    async def scenario() -> None:
        async with LiveStreamClient(ApiSettings(), transport=httpx.MockTransport(respond)) as client:
            session = session_for(client)
            async with session.subscribe() as subscription:
                final = await next_until(subscription, lambda u: u.status is LiveStatus.ENDED)
                await wait_until(lambda: not session.running)
                async with session.subscribe() as late:
                    seconds = times(late.snapshot)
        assert final.winning_team is None
        assert len(seconds) > 60
        assert seconds == list(range(seconds[0], seconds[-1] + 1))

    run(scenario)


def two_heroes(first: int, last: int) -> list[LiveRow]:
    return [
        row
        for second in range(first, last + 1)
        for row in (
            player(tick_at(second), 1, HK, pawn=pawn(41), hero_id=11, net_worth=1000 + second),
            player(tick_at(second), 2, AM, pawn=pawn(42), hero_id=12),
        )
    ]


async def collect_until(subscription: LiveSubscription, done: Callable[[list[LiveUpdate]], bool]) -> list[LiveUpdate]:
    updates: list[LiveUpdate] = []
    while not done(updates):
        updates.append(await subscription.next())
    return updates


def sent_times(updates: list[LiveUpdate]) -> list[int]:
    return [time for update in updates for time in update.series_times]


def test_updates_send_each_kill_and_grid_time_once_and_snapshots_hold_them_all() -> None:
    async def scenario() -> None:
        connections = match(first=100, last=140, events=[event(tick_at(115), "hero_killed", victim=42, attacker=41)])
        connections[LiveQuery.PLAYERS] = [[*two_heroes(100, 141), HOLD]]
        session = session_for(FakeSource(connections))
        async with session.subscribe() as subscription:
            updates = await collect_until(subscription, lambda updates: 130 in sent_times(updates))
            assert sent_times(updates) == [100, 110, 120, 130]
            assert [(kill.time_s, kill.victim_slot, kill.killer_slot) for u in updates for kill in u.kills] == [
                (115, 2, 1)
            ]
            assert [p.slot for p in updates[-1].players] == [1, 2]
            assert updates[-1].swings == []
            with_series = [u for u in updates if u.series_times]
            assert all(len(s.net_worth) == len(u.series_times) for u in with_series for s in u.player_series)
            async with session.subscribe() as late:
                snapshot = late.snapshot
        assert snapshot.series_times == [100, 110, 120, 130]
        assert [kill.time_s for kill in snapshot.kills] == [115]
        [hidden_king, _] = snapshot.player_series
        assert hidden_king.net_worth == [1100, 1110, 1120, 1130]
        await session.close()

    run(scenario)


def test_an_ended_match_sends_its_last_second_as_a_grid_time() -> None:
    async def scenario() -> None:
        connections = match(first=100, last=135, rules_rows=[rules(tick_at(100)), rules(tick_at(135), winning_team=HK)])
        connections[LiveQuery.PLAYERS] = [[*two_heroes(100, 136), HOLD]]
        session = session_for(FakeSource(connections))
        async with session.subscribe() as subscription:
            updates = await collect_until(
                subscription, lambda updates: bool(updates) and updates[-1].status is LiveStatus.ENDED
            )
        assert sent_times(updates) == [100, 110, 120, 130, 135]
        await session.close()

    run(scenario)
