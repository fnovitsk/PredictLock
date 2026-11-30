import asyncio
import json
import re
from collections.abc import AsyncIterator, Callable
from pathlib import Path
from typing import Any

import httpx
import pytest

from predictlock.api_client import ApiSettings
from predictlock.api_client.live import (
    LIVE_QUERIES,
    LIVE_QUERY_PATH,
    InvalidLiveQueryError,
    LiveItem,
    LiveQuery,
    LiveRateLimitedError,
    LiveRequestError,
    LiveRow,
    LiveStreamClient,
    LiveStreamDroppedError,
    NotInGameError,
    RelayWaiting,
)
from predictlock.teams import Team

Handler = Callable[[httpx.Request], httpx.Response]
END = "event: end\ndata: {}\n\n"
FIXTURE_DIR = Path(__file__).parent / "fixtures" / "live_146254641"


def sse(*rows: dict[str, Any], end: bool = True) -> str:
    body = "".join(f"data: {json.dumps(row)}\n\n" for row in rows)
    return body + (END if end else "")


def collect(handler: Handler, query: LiveQuery = LiveQuery.PLAYERS, match_id: int = 123) -> list[LiveItem]:
    async def run() -> list[LiveItem]:
        async with LiveStreamClient(ApiSettings(), transport=httpx.MockTransport(handler)) as client:
            return [item async for item in client.stream(match_id, query)]

    return asyncio.run(run())


def respond(text: str, status: int = 200, headers: dict[str, str] | None = None) -> Handler:
    return lambda request: httpx.Response(status, content=text.encode(), headers=headers)


def rows(items: list[LiveItem]) -> list[dict[str, Any]]:
    return [item.values for item in items if isinstance(item, LiveRow)]


class DroppingStream(httpx.AsyncByteStream):
    def __init__(self, text: str) -> None:
        self._text = text

    async def __aiter__(self) -> AsyncIterator[bytes]:
        yield self._text.encode()
        raise httpx.RemoteProtocolError("peer closed connection without sending complete message body")


def test_requests_the_query_for_the_match_with_a_user_agent() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, content=END.encode())

    collect(handler, LiveQuery.EVENTS, match_id=146233521)
    request = seen[0]
    assert request.url.path == LIVE_QUERY_PATH
    assert request.url.params["match_id"] == "146233521"
    assert request.url.params["query"] == LIVE_QUERIES[LiveQuery.EVENTS]
    assert request.headers["User-Agent"] == ApiSettings().user_agent


def test_yields_rows_with_their_query_and_tick() -> None:
    items = collect(respond(sse({"tick": 64, "entity": 1, "net_worth": 600}, {"tick": 65, "entity": 1})))
    assert [item.tick for item in items if isinstance(item, LiveRow)] == [64, 65]
    assert {item.query for item in items if isinstance(item, LiveRow)} == {LiveQuery.PLAYERS}
    assert rows(items)[0]["net_worth"] == 600


def test_maps_live_team_numbers_to_teams() -> None:
    items = collect(respond(sse({"tick": 1, "team": 2}, {"tick": 1, "team": 3}, {"tick": 1, "team": 1})))
    assert [row["team"] for row in rows(items)] == [Team.HIDDEN_KING, Team.ARCHMOTHER, None]


def test_maps_the_winning_team() -> None:
    items = collect(respond(sse({"tick": 1, "winning_team": 3}, {"tick": 2, "winning_team": -1})), LiveQuery.RULES)
    assert [row["winning_team"] for row in rows(items)] == [Team.ARCHMOTHER, None]


def test_keeps_a_missing_team_as_none() -> None:
    assert rows(collect(respond(sse({"tick": 1, "team": None}))))[0]["team"] is None


def test_decodes_enum_columns_from_little_endian_hex() -> None:
    row = {"tick": 1, "game_state": "0700000000000000", "street_brawl_state": "0200000000000000"}
    decoded = rows(collect(respond(sse(row)), LiveQuery.RULES))[0]
    assert (decoded["game_state"], decoded["street_brawl_state"]) == (7, 2)


def test_status_events_mean_the_relay_is_not_ready() -> None:
    message = "Broadcast relay not ready yet (attempt 1: Valve relay: Broadcast not ready), retrying..."
    text = f"event: status\ndata: {json.dumps({'message': message})}\n\n" + sse({"tick": 1})
    items = collect(respond(text))
    assert items[0] == RelayWaiting(message=message)
    assert isinstance(items[1], LiveRow)


def test_end_event_stops_the_stream() -> None:
    items = collect(respond(sse({"tick": 1}) + sse({"tick": 2})))
    assert [item.tick for item in items if isinstance(item, LiveRow)] == [1]


def test_stream_closed_without_end_is_a_drop() -> None:
    with pytest.raises(LiveStreamDroppedError):
        collect(respond(sse({"tick": 1}, end=False)))


def test_connection_lost_mid_stream_is_a_drop() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, stream=DroppingStream(sse({"tick": 1}, end=False)))

    with pytest.raises(LiveStreamDroppedError):
        collect(handler)


def test_match_not_in_game() -> None:
    body = '{"status":500,"error":"Internal server error: Failed to spectate match: \\"k_eNotInGame\\""}'
    with pytest.raises(NotInGameError) as raised:
        collect(respond(body, status=500), match_id=999)
    assert raised.value.match_id == 999


def test_rate_limited_carries_the_retry_delay() -> None:
    body = '{"status":429,"error":{"type":"IP","quota":{"limit":20,"period":60}}}'
    with pytest.raises(LiveRateLimitedError) as raised:
        collect(respond(body, status=429, headers={"retry-after": "42"}))
    assert raised.value.retry_after_s == 42


def test_invalid_query_as_an_error_event() -> None:
    text = 'event: error\ndata: {"status":400,"error":"Invalid query: No field named \\"m_iLane\\""}\n\n' + END
    with pytest.raises(InvalidLiveQueryError):
        collect(respond(text))


def test_invalid_query_as_a_status_code() -> None:
    with pytest.raises(InvalidLiveQueryError):
        collect(respond('{"status":400,"error":"Invalid query: oops"}', status=400))


def test_other_error_events_carry_their_status() -> None:
    text = 'event: error\ndata: {"status":502,"error":"Bad gateway"}\n\n' + END
    with pytest.raises(LiveRequestError) as raised:
        collect(respond(text))
    assert raised.value.status_code == 502


def test_other_statuses_are_request_errors() -> None:
    with pytest.raises(LiveRequestError) as raised:
        collect(respond("bad gateway", status=502))
    assert raised.value.status_code == 502


def fixture_rows(query: LiveQuery) -> list[dict[str, Any]]:
    text = (FIXTURE_DIR / f"{query}.sse").read_text(encoding="utf-8")
    return rows(collect(respond(text), query))


@pytest.mark.parametrize("query", list(LiveQuery))
def test_recorded_rows_have_only_neutral_names(query: LiveQuery) -> None:
    recorded = fixture_rows(query)
    names = {name for row in recorded for name in row}
    assert recorded
    assert not [name for name in names if name.startswith("m_") or "amber" in name or "sapphire" in name]


def test_recorded_players_have_six_per_team_on_every_tick() -> None:
    players = fixture_rows(LiveQuery.PLAYERS)
    entities: dict[tuple[int, Team], set[int]] = {}
    for row in players:
        if row["team"] is not None:
            entities.setdefault((row["tick"], row["team"]), set()).add(row["entity"])
    assert {len(found) for found in entities.values()} == {6}
    assert len(entities) == 2 * len({row["tick"] for row in players})


def test_recorded_rules_decode_the_game_state() -> None:
    rules = fixture_rows(LiveQuery.RULES)
    assert {row["street_brawl_state"] for row in rules} == {0}
    assert {row["winning_team"] for row in rules} == {None}
    assert all(row["game_start"] > 0 for row in rules)


def test_recorded_objectives_start_with_a_create_row_per_entity() -> None:
    objectives = fixture_rows(LiveQuery.OBJECTIVES)
    first_tick = objectives[0]["tick"]
    created = {(row["kind"], row["entity"]) for row in objectives if row["tick"] == first_tick}
    assert created == {(row["kind"], row["entity"]) for row in objectives}
    assert {row["delta"] for row in objectives if row["tick"] == first_tick} == {"create"}


@pytest.mark.parametrize("query", list(LiveQuery))
def test_queries_keep_old_team_names_out_of_their_aliases(query: LiveQuery) -> None:
    aliases = set(re.findall(r" AS (\w+)", LIVE_QUERIES[query])) - {"BIGINT"}
    assert "tick" not in aliases
    assert aliases
    assert not [alias for alias in aliases if "amber" in alias.lower() or "sapphire" in alias.lower()]
