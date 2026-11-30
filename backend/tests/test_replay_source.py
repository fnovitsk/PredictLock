import gzip
import json
from pathlib import Path

import pytest

from predictlock.ingest.paths import DataPaths
from predictlock.replay.source import (
    MatchNotAvailableError,
    NotStandardMatchError,
    ReplaySource,
)
from predictlock.teams import Team

FIXTURE = Path(__file__).parent / "fixtures" / "bulk_matches.json"
MATCHES = {match["match_id"]: match for match in json.loads(FIXTURE.read_text(encoding="utf-8"))}
MATCH_ID = 143783796


class FakeClient:
    def __init__(self, lines: dict[int, bytes] | None = None, game_modes: dict[int, str] | None = None) -> None:
        self.lines = lines or {}
        self.game_modes = game_modes or {}
        self.fetched: list[int] = []
        self.mode_lookups: list[int] = []

    def fetch_match(self, match_id: int) -> bytes | None:
        self.fetched.append(match_id)
        return self.lines.get(match_id)

    def match_game_mode(self, match_id: int) -> str | None:
        self.mode_lookups.append(match_id)
        return self.game_modes.get(match_id)


def raw_line(match_id: int) -> bytes:
    return json.dumps(MATCHES[match_id]).encode()


def make_source(tmp_path: Path, client: FakeClient) -> ReplaySource:
    return ReplaySource(client=client, paths=DataPaths(root=tmp_path))


def test_cache_miss_fetches_once_and_writes_the_raw_line(tmp_path: Path) -> None:
    client = FakeClient(lines={MATCH_ID: raw_line(MATCH_ID)})
    source = make_source(tmp_path, client)

    source.load(MATCH_ID)

    assert client.fetched == [MATCH_ID]
    assert source.cache_file(MATCH_ID) == tmp_path / "replay" / f"{MATCH_ID}.ndjson.gz"
    with gzip.open(source.cache_file(MATCH_ID), "rb") as handle:
        assert handle.read() == raw_line(MATCH_ID)


def test_cache_hit_does_not_call_the_client(tmp_path: Path) -> None:
    make_source(tmp_path, FakeClient(lines={MATCH_ID: raw_line(MATCH_ID)})).load(MATCH_ID)
    client = FakeClient()

    replay = make_source(tmp_path, client).load(MATCH_ID)

    assert client.fetched == []
    assert replay.match["match_id"] == MATCH_ID


def test_no_temporary_file_is_left_behind(tmp_path: Path) -> None:
    make_source(tmp_path, FakeClient(lines={MATCH_ID: raw_line(MATCH_ID)})).load(MATCH_ID)

    assert [path.name for path in (tmp_path / "replay").iterdir()] == [f"{MATCH_ID}.ndjson.gz"]


def test_loaded_match_holds_the_parsed_tables(tmp_path: Path) -> None:
    replay = make_source(tmp_path, FakeClient(lines={MATCH_ID: raw_line(MATCH_ID)})).load(MATCH_ID)
    tables = replay.tables

    assert replay.match["duration_s"] == MATCHES[MATCH_ID]["duration_s"]
    assert replay.match["winning_team"] in {team.value for team in Team}
    assert len(tables.players) == 12
    assert set(tables.players["team"]) == {team.value for team in Team}
    for table in (tables.players, tables.player_stats, tables.deaths, tables.objectives, tables.mid_boss):
        assert set(table["match_id"]) <= {MATCH_ID}
    assert tables.player_stats["time_stamp_s"].max() == MATCHES[MATCH_ID]["duration_s"]
    assert len(tables.deaths) > 0
    assert len(tables.objectives) > 0


def test_missing_match_raises_and_writes_nothing(tmp_path: Path) -> None:
    client = FakeClient()
    source = make_source(tmp_path, client)

    with pytest.raises(MatchNotAvailableError) as error:
        source.load(146189911)

    assert error.value.match_id == 146189911
    assert client.mode_lookups == [146189911]
    assert not source.cache_dir.exists()


def test_missing_match_is_asked_for_again(tmp_path: Path) -> None:
    client = FakeClient()
    source = make_source(tmp_path, client)

    for _ in range(2):
        with pytest.raises(MatchNotAvailableError):
            source.load(146189911)

    assert client.fetched == [146189911, 146189911]


def test_street_brawl_match_raises_not_standard(tmp_path: Path) -> None:
    client = FakeClient(game_modes={145555897: "StreetBrawl"})

    with pytest.raises(NotStandardMatchError) as error:
        make_source(tmp_path, client).load(145555897)

    assert error.value.game_mode == "StreetBrawl"


def test_normal_game_mode_after_a_miss_still_means_not_available(tmp_path: Path) -> None:
    client = FakeClient(game_modes={146189911: "Normal"})

    with pytest.raises(MatchNotAvailableError):
        make_source(tmp_path, client).load(146189911)
