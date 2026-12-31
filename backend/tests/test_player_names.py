import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from predictlock.api_client import ApiRequestError
from predictlock.assets.names import PlayerNameCache
from predictlock.ingest.paths import DataPaths
from predictlock.model.store import ModelStore
from predictlock.replay.source import ReplayMatch, replay_match
from predictlock.server.app import create_app
from test_live_session import FakeSource as FakeLiveSource
from test_server import MATCH_ID, MATCHES, FakeSource

ACCOUNTS = {1: 100, 2: 200, 3: 300}


def with_accounts(match: dict) -> dict:
    players = [{**player, "account_id": 100 * player["player_slot"]} for player in match["players"]]
    return {**match, "players": players}


class AccountSource(FakeSource):
    def load(self, match_id: int) -> ReplayMatch:
        self.loaded.append(match_id)
        return replay_match(with_accounts(MATCHES[match_id]))


class FakeProfiles:
    def __init__(self, error: Exception | None = None) -> None:
        self.error = error
        self.asked: list[list[int]] = []

    def steam_names(self, account_ids: list[int]) -> dict[int, str]:
        self.asked.append(account_ids)
        if self.error is not None:
            raise self.error
        return {100: "Alpha", 300: "Gamma"}


class SlowProfiles(FakeProfiles):
    def steam_names(self, account_ids: list[int]) -> dict[int, str]:
        names = super().steam_names(account_ids)
        time.sleep(0.05)
        return names


def test_names_are_fetched_once_per_match_and_kept_on_disk(tmp_path: Path) -> None:
    profiles = FakeProfiles()
    cache = PlayerNameCache(source=profiles, paths=DataPaths(tmp_path))

    first = cache.names(1, ACCOUNTS)
    second = cache.names(1, ACCOUNTS)

    assert first == second == {1: "Alpha", 3: "Gamma"}
    assert profiles.asked == [[100, 200, 300]]
    assert cache.names_file(1).exists()


def test_parallel_first_requests_fetch_the_names_once(tmp_path: Path) -> None:
    profiles = SlowProfiles()
    cache = PlayerNameCache(source=profiles, paths=DataPaths(tmp_path))

    with ThreadPoolExecutor(max_workers=12) as pool:
        results = list(pool.map(lambda _: cache.names(1, ACCOUNTS), range(12)))

    assert results == [{1: "Alpha", 3: "Gamma"}] * 12
    assert len(profiles.asked) == 1


def test_a_failed_lookup_is_not_cached(tmp_path: Path) -> None:
    cache = PlayerNameCache(
        source=FakeProfiles(ApiRequestError("/v1/players/steam", 500, "")), paths=DataPaths(tmp_path)
    )

    with pytest.raises(ApiRequestError):
        cache.names(1, ACCOUNTS)

    assert not cache.names_file(1).exists()


def test_replay_keeps_each_slots_account() -> None:
    accounts = replay_match(with_accounts(MATCHES[MATCH_ID])).accounts

    assert accounts == {slot: 100 * slot for slot in range(1, 13)}


def test_replay_without_accounts_has_none() -> None:
    assert replay_match(MATCHES[MATCH_ID]).accounts == {}


def names_app(models_dir: Path, tmp_path: Path, profiles: FakeProfiles) -> TestClient:
    names = PlayerNameCache(source=profiles, paths=DataPaths(tmp_path))
    return TestClient(create_app(ModelStore(models_dir), AccountSource(), FakeLiveSource({}), names=names))


def test_names_route_lists_slot_and_name(models_dir: Path, tmp_path: Path) -> None:
    profiles = FakeProfiles()
    response = names_app(models_dir, tmp_path, profiles).get(f"/api/matches/{MATCH_ID}/names")

    assert response.status_code == 200
    assert profiles.asked == [[100 * slot for slot in range(1, 13)]]
    assert response.json() == [{"slot": 1, "name": "Alpha"}, {"slot": 3, "name": "Gamma"}]


def test_names_route_is_502_when_steam_profiles_fail(models_dir: Path, tmp_path: Path) -> None:
    profiles = FakeProfiles(ApiRequestError("/v1/players/steam", 500, ""))

    response = names_app(models_dir, tmp_path, profiles).get(f"/api/matches/{MATCH_ID}/names")

    assert response.status_code == 502


def test_names_route_without_a_cache_is_503(models_dir: Path) -> None:
    client = TestClient(create_app(ModelStore(models_dir), FakeSource(), FakeLiveSource({})))

    assert client.get(f"/api/matches/{MATCH_ID}/names").status_code == 503
