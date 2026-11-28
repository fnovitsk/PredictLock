import json
from datetime import UTC, datetime
from pathlib import Path

import pyarrow as pa
import pytest

from predictlock.ingest.parse import parse_matches
from predictlock.ingest.schemas import GOLD_SOURCE_FIELDS, SNAPSHOT_FIELDS, TABLES

FIXTURE = Path(__file__).parent / "fixtures" / "bulk_matches.json"
HIDDEN_KING_WIN = 143783796
ARCHMOTHER_WIN_WITH_LEAVERS = 143787450


@pytest.fixture(scope="module")
def raw() -> list[dict]:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def tables(raw: list[dict]) -> dict[str, pa.Table]:
    return parse_matches(raw)


def rows(tables: dict[str, pa.Table], name: str, match_id: int) -> list[dict]:
    return [row for row in tables[name].to_pylist() if row["match_id"] == match_id]


def test_every_table_uses_its_schema(tables: dict[str, pa.Table]) -> None:
    assert set(tables) == set(TABLES)
    for name, table in tables.items():
        assert table.schema == TABLES[name]


def test_no_table_stores_player_identity_or_rank(tables: dict[str, pa.Table]) -> None:
    columns = {column for table in tables.values() for column in table.column_names}

    assert not {column for column in columns if "account" in column or "rank" in column}


def test_no_old_team_names_reach_any_table(tables: dict[str, pa.Table]) -> None:
    text = json.dumps([table.to_pylist() for table in tables.values()], default=str).lower()

    assert "amber" not in text
    assert "sapphire" not in text
    assert "team0" not in text
    assert "team1" not in text


def test_match_rows(tables: dict[str, pa.Table]) -> None:
    [hidden_king_win] = rows(tables, "matches", HIDDEN_KING_WIN)
    [archmother_win] = rows(tables, "matches", ARCHMOTHER_WIN_WITH_LEAVERS)

    assert hidden_king_win["winning_team"] == "hidden_king"
    assert archmother_win["winning_team"] == "archmother"
    assert hidden_king_win["match_mode"] == "Ranked"
    assert hidden_king_win["start_time"].tzinfo is not None
    assert hidden_king_win["leaver_count"] == 0
    assert hidden_king_win["first_leave_s"] is None


def test_start_time_is_read_as_utc(raw: list[dict], tables: dict[str, pa.Table]) -> None:
    [match] = rows(tables, "matches", HIDDEN_KING_WIN)
    expected = datetime.fromisoformat(raw[0]["start_time"]).replace(tzinfo=UTC)

    assert match["start_time"] == expected


def test_leavers_are_counted(tables: dict[str, pa.Table]) -> None:
    [match] = rows(tables, "matches", ARCHMOTHER_WIN_WITH_LEAVERS)
    leavers = {
        row["player_slot"]: row["abandon_match_time_s"]
        for row in rows(tables, "players", ARCHMOTHER_WIN_WITH_LEAVERS)
        if row["abandon_match_time_s"] is not None
    }

    assert match["leaver_count"] == 2
    assert match["first_leave_s"] == 600
    assert leavers == {5: 600, 8: 900}


def test_players_split_six_per_team(tables: dict[str, pa.Table]) -> None:
    players = rows(tables, "players", HIDDEN_KING_WIN)

    assert len(players) == 12
    assert sorted(row["player_slot"] for row in players) == list(range(1, 13))
    assert [row["team"] for row in players].count("hidden_king") == 6
    assert [row["team"] for row in players].count("archmother") == 6


def test_player_stats_keep_every_snapshot_field(raw: list[dict], tables: dict[str, pa.Table]) -> None:
    stats = rows(tables, "player_stats", HIDDEN_KING_WIN)
    first_player = raw[0]["players"][0]
    [row] = [
        row
        for row in stats
        if row["player_slot"] == first_player["player_slot"]
        and row["time_stamp_s"] == first_player["stats"][0]["time_stamp_s"]
    ]

    assert len(stats) == 12 * 3
    for name in SNAPSHOT_FIELDS + GOLD_SOURCE_FIELDS:
        assert row[name] == first_player["stats"][0][name]


def test_deaths_mark_kills_by_enemy_heroes(tables: dict[str, pa.Table]) -> None:
    deaths = rows(tables, "deaths", HIDDEN_KING_WIN)
    teams = {row["player_slot"]: row["team"] for row in rows(tables, "players", HIDDEN_KING_WIN)}
    [no_hero_killer] = [row for row in deaths if row["killer_slot"] not in teams]

    assert no_hero_killer["by_enemy_hero"] is False
    assert (no_hero_killer["victim_slot"], no_hero_killer["game_time_s"]) == (4, 117)
    for row in deaths:
        if row["killer_slot"] in teams:
            assert row["by_enemy_hero"] == (teams[row["killer_slot"]] != teams[row["victim_slot"]])


def test_death_positions_are_split_into_coordinates(raw: list[dict], tables: dict[str, pa.Table]) -> None:
    first_death = raw[0]["players"][0]["death_details"][0]
    [row] = [
        row
        for row in rows(tables, "deaths", HIDDEN_KING_WIN)
        if row["victim_slot"] == raw[0]["players"][0]["player_slot"]
        and row["game_time_s"] == first_death["game_time_s"]
    ]

    assert [row["death_x"], row["death_y"], row["death_z"]] == pytest.approx(first_death["death_pos"])
    assert [row["killer_x"], row["killer_y"], row["killer_z"]] == pytest.approx(first_death["killer_pos"])


def test_items_keep_sold_times_and_null_unsold(raw: list[dict], tables: dict[str, pa.Table]) -> None:
    items = rows(tables, "items", HIDDEN_KING_WIN)
    raw_items = [item for player in raw[0]["players"] for item in player["items"]]

    assert len(items) == len(raw_items)
    assert sum(row["sold_time_s"] is not None for row in items) == sum(i["sold_time_s"] > 0 for i in raw_items)
    assert all(row["sold_time_s"] is None or row["sold_time_s"] > 0 for row in items)


def test_objectives_name_the_destroyer_as_the_other_team(tables: dict[str, pa.Table]) -> None:
    objectives = rows(tables, "objectives", HIDDEN_KING_WIN)

    assert len(objectives) == 20
    for row in objectives:
        if row["destroyed_time_s"] is not None:
            assert {row["owner_team"], row["destroyer_team"]} == {"hidden_king", "archmother"}


def test_standing_objectives_have_no_destroyer(tables: dict[str, pa.Table]) -> None:
    standing = [row for row in rows(tables, "objectives", HIDDEN_KING_WIN) if row["destroyed_time_s"] is None]

    assert [(row["objective"], row["owner_team"], row["destroyer_team"]) for row in standing] == [
        ("Tier2Lane3", "hidden_king", None),
        ("BarrackBossLane1", "archmother", None),
        ("BarrackBossLane4", "archmother", None),
    ]


def test_mid_boss_keeps_stolen_rejuvenators(tables: dict[str, pa.Table]) -> None:
    kills = rows(tables, "mid_boss", HIDDEN_KING_WIN)

    assert [(row["destroyed_time_s"], row["team_killed"], row["team_claimed"]) for row in kills] == [
        (1178, "hidden_king", "hidden_king"),
        (1681, "archmother", "hidden_king"),
    ]
    assert rows(tables, "mid_boss", ARCHMOTHER_WIN_WITH_LEAVERS) == []


def test_missing_optional_sections_give_empty_tables() -> None:
    match = {
        "match_id": 1,
        "start_time": "2026-11-20 12:00:00",
        "duration_s": 1500,
        "winning_team": "Team1",
        "players": [{"player_slot": 1, "team": "Team0", "hero_id": 7}],
    }

    tables = parse_matches([match])

    assert tables["matches"].num_rows == 1
    assert tables["players"].num_rows == 1
    for name in ("player_stats", "deaths", "items", "objectives", "mid_boss"):
        assert tables[name].num_rows == 0


def test_aborted_match_without_a_winning_team_is_kept_with_a_null_winner() -> None:
    match = {
        "match_id": 2,
        "start_time": "2026-10-27 11:43:41",
        "duration_s": 121,
        "winning_team": "Spectator",
        "not_scored": True,
        "players": [{"player_slot": 1, "team": "Team0", "hero_id": 7}],
    }

    [row] = parse_matches([match])["matches"].to_pylist()

    assert row["winning_team"] is None
    assert row["not_scored"] is True
