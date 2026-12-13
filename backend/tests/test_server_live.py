import asyncio
import json
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from starlette.testclient import WebSocketTestSession
from starlette.websockets import WebSocketDisconnect

from predictlock.api_client.live import (
    LiveQuery,
    LiveRateLimitedError,
    LiveRequestError,
    NotInGameError,
    RelayWaiting,
)
from predictlock.live.session import LiveSessionSettings
from predictlock.model.store import ModelStore
from predictlock.server.app import create_app
from test_live_session import FAST, HOLD, FakeSource, match
from test_live_state import AM, event, rules, tick_at
from test_server import FakeSource as FakeReplaySource

MATCH_ID = 146254641


@contextmanager
def live_client(
    models_dir: Path, source: FakeSource, settings: LiveSessionSettings = FAST, timeout_s: float = 5.0
) -> Iterator[TestClient]:
    app = create_app(ModelStore(models_dir), FakeReplaySource(), source, settings, timeout_s)
    with TestClient(app) as client:
        yield client


def receive_until(websocket: WebSocketTestSession, status: str) -> list[dict[str, Any]]:
    messages = []
    while True:
        message = websocket.receive_json()
        messages.append(message)
        if message["status"] == status:
            return messages


def wait_until_called(source: FakeSource, query: LiveQuery, count: int) -> None:
    deadline = time.monotonic() + 5
    while source.count(query) < count and time.monotonic() < deadline:
        time.sleep(0.01)


def test_live_check_follows_a_live_match(models_dir: Path) -> None:
    source = FakeSource(match())
    with live_client(models_dir, source) as client:
        response = client.get(f"/api/matches/{MATCH_ID}/live")
    assert response.status_code == 200
    assert response.json() == {"match_id": MATCH_ID, "status": "live"}


def test_live_check_reports_waiting_for_the_relay(models_dir: Path) -> None:
    source = FakeSource({LiveQuery.RULES: [[RelayWaiting("Broadcast relay not ready"), HOLD]]})
    with live_client(models_dir, source) as client:
        response = client.get(f"/api/matches/{MATCH_ID}/live")
    assert response.json()["status"] == "waiting_for_relay"


def test_live_check_gives_up_waiting_but_keeps_connecting(models_dir: Path) -> None:
    source = FakeSource({LiveQuery.RULES: [[asyncio.Event(), HOLD]]})
    with live_client(models_dir, source, timeout_s=0.05) as client:
        response = client.get(f"/api/matches/{MATCH_ID}/live")
    assert response.json()["status"] == "connecting"


@pytest.mark.parametrize(
    ("steps", "status_code", "error"),
    [
        ([[NotInGameError(MATCH_ID)]], 404, "not_live"),
        ([[rules(tick_at(100), street_brawl_state=2), HOLD]], 422, "not_standard"),
        ([[LiveRateLimitedError(0.01)], [LiveRateLimitedError(0.01)]], 429, "rate_limited"),
        ([[LiveRequestError(503, "unavailable")]], 502, "upstream"),
    ],
)
def test_live_check_errors(models_dir: Path, steps: list[list[Any]], status_code: int, error: str) -> None:
    with live_client(models_dir, FakeSource({LiveQuery.RULES: steps})) as client:
        response = client.get(f"/api/matches/{MATCH_ID}/live")
    assert response.status_code == status_code
    assert response.json()["detail"]["error"] == error
    assert response.json()["detail"]["message"]


def test_live_check_without_a_model_is_503(tmp_path: Path) -> None:
    source = FakeSource(match())
    with live_client(tmp_path / "models", source) as client:
        response = client.get(f"/api/matches/{MATCH_ID}/live")
    assert response.status_code == 503
    assert source.calls == []


def test_live_check_rejects_invalid_ids(models_dir: Path) -> None:
    source = FakeSource(match())
    with live_client(models_dir, source) as client:
        response = client.get("/api/matches/0/live")
    assert response.status_code == 422
    assert source.calls == []


def test_websocket_sends_a_snapshot_then_updates_until_the_end(models_dir: Path) -> None:
    source = FakeSource(match(last=112, events=[event(tick_at(108), "game_over", team=AM)]))
    with live_client(models_dir, source) as client, client.websocket_connect(f"/api/live/{MATCH_ID}") as websocket:
        messages = receive_until(websocket, "ended")
        with pytest.raises(WebSocketDisconnect):
            websocket.receive_json()
    assert messages[0]["type"] == "snapshot"
    assert all(message["type"] == "update" for message in messages[1:])
    final = messages[-1]
    assert final["winning_team"] == "archmother"
    assert final["model_version"] == "logistic-20261129T1405Z"
    assert final["objectives"][-1] == {
        "time_s": 108,
        "objective": "Core",
        "tier": "patron",
        "destroyer_team": "archmother",
    }
    seconds = [point["time_s"] for message in messages for point in message["points"]]
    assert sorted(set(seconds)) == list(range(100, 109))
    assert all(0 < point["p_hidden_king_win"] < 1 for message in messages for point in message["points"])


def test_websocket_messages_use_the_new_team_names_only(models_dir: Path) -> None:
    source = FakeSource(match(last=112, events=[event(tick_at(108), "game_over", team=AM)]))
    with live_client(models_dir, source) as client, client.websocket_connect(f"/api/live/{MATCH_ID}") as websocket:
        text = json.dumps(receive_until(websocket, "ended")).lower()
    assert "amber" not in text
    assert "sapphire" not in text


def test_a_check_and_the_websocket_share_one_session(models_dir: Path) -> None:
    source = FakeSource(match())
    with live_client(models_dir, source, replace(FAST, grace_s=5)) as client:
        assert client.get(f"/api/matches/{MATCH_ID}/live").status_code == 200
        with (
            client.websocket_connect(f"/api/live/{MATCH_ID}") as first,
            client.websocket_connect(f"/api/live/{MATCH_ID}") as second,
        ):
            assert first.receive_json()["type"] == "snapshot"
            snapshot = second.receive_json()
    assert snapshot["status"] == "live"
    assert [point["time_s"] for point in snapshot["points"]] == list(range(100, 110))
    assert source.count(LiveQuery.RULES) == 1


def test_websocket_sends_a_failure_and_closes(models_dir: Path) -> None:
    source = FakeSource({LiveQuery.RULES: [[NotInGameError(MATCH_ID)]]})
    with live_client(models_dir, source) as client, client.websocket_connect(f"/api/live/{MATCH_ID}") as websocket:
        messages = receive_until(websocket, "failed")
        with pytest.raises(WebSocketDisconnect):
            websocket.receive_json()
    assert messages[-1]["failure"]["error"] == "not_live"


def test_websocket_without_a_model_sends_an_error(tmp_path: Path) -> None:
    with (
        live_client(tmp_path / "models", FakeSource({})) as client,
        client.websocket_connect(f"/api/live/{MATCH_ID}") as websocket,
    ):
        message = websocket.receive_json()
        with pytest.raises(WebSocketDisconnect):
            websocket.receive_json()
    assert (message["type"], message["error"]) == ("error", "no_model")


def test_closing_the_last_websocket_stops_the_streams_after_the_grace_period(models_dir: Path) -> None:
    connections = match()
    for query in LiveQuery:
        connections[query].append([HOLD])
    source = FakeSource(connections)
    with live_client(models_dir, source) as client:
        with client.websocket_connect(f"/api/live/{MATCH_ID}") as websocket:
            receive_until(websocket, "live")
        time.sleep(0.2)
        with client.websocket_connect(f"/api/live/{MATCH_ID}") as websocket:
            snapshot = websocket.receive_json()
            wait_until_called(source, LiveQuery.RULES, 2)
    assert snapshot["status"] == "reconnecting"
    assert source.count(LiveQuery.RULES) == 2


def test_websocket_messages_carry_players_series_and_swings(models_dir: Path) -> None:
    source = FakeSource(match(last=112, events=[event(tick_at(108), "game_over", team=AM)]))
    with live_client(models_dir, source) as client, client.websocket_connect(f"/api/live/{MATCH_ID}") as websocket:
        messages = receive_until(websocket, "ended")
    final = messages[-1]
    assert [(player["slot"], player["team"]) for player in final["players"]] == [(1, "hidden_king"), (2, "archmother")]
    assert final["swings"] == []
    series_times = [time for message in messages for time in message["series_times"]]
    assert series_times == [100, 108]
    with_series = [message for message in messages if message["series_times"]]
    assert all(
        len(series["net_worth"]) == len(message["series_times"])
        for message in with_series
        for series in message["player_series"]
    )
