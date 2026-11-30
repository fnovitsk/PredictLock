import json
from pathlib import Path

import pandas as pd
import pytest

from predictlock.features.bulk import BulkTables, bulk_states
from predictlock.features.replay import replay_states
from predictlock.features.state import STATE_COLUMNS, StateField, state_column
from predictlock.ingest.parse import parse_matches
from predictlock.teams import Team

FIXTURE = Path(__file__).parent / "fixtures" / "bulk_matches.json"
HK, AM = Team.HIDDEN_KING, Team.ARCHMOTHER
HK_SLOT, AM_SLOT = 1, 2


def column(team: Team, field: StateField) -> str:
    return state_column(team, field)


def stats_row(slot: int, time: int, **values: int) -> dict[str, int]:
    row = {
        "match_id": 1,
        "player_slot": slot,
        "time_stamp_s": time,
        "net_worth": 0,
        "level": 0,
        "kills": 0,
        "gold_player": 0,
        "gold_player_orbs": 0,
        "gold_source_assists_gold": 0,
        "gold_source_assists_gold_orbs": 0,
        "gold_death_loss": 0,
        "gold_boss": 0,
        "gold_boss_orb": 0,
    }
    return {**row, **values}


def synthetic_tables() -> BulkTables:
    players = pd.DataFrame({"match_id": 1, "player_slot": [HK_SLOT, AM_SLOT], "team": [HK.value, AM.value]})
    player_stats = pd.DataFrame(
        [
            stats_row(HK_SLOT, 180, net_worth=2000, level=4, kills=1, gold_player=300),
            stats_row(
                HK_SLOT, 360, net_worth=4000, level=7, kills=3, gold_player=900, gold_death_loss=200, gold_boss=400
            ),
            stats_row(AM_SLOT, 180, net_worth=1500, level=3),
            stats_row(AM_SLOT, 360, net_worth=2500, level=5, gold_player=300),
        ]
    )
    deaths = pd.DataFrame(
        {
            "match_id": 1,
            "victim_slot": [AM_SLOT, HK_SLOT, AM_SLOT],
            "killer_slot": [HK_SLOT, AM_SLOT, HK_SLOT],
            "by_enemy_hero": [True, True, True],
            "game_time_s": [200, 240, 300],
            "death_duration_s": [10, 10, 10],
        }
    )
    objectives = pd.DataFrame(
        {"match_id": 1, "objective": ["Tier1Lane1"], "destroyer_team": [HK.value], "destroyed_time_s": [330]}
    )
    mid_boss = pd.DataFrame(columns=["match_id", "destroyed_time_s", "team_killed", "team_claimed"])
    return BulkTables(players, player_stats, deaths, objectives, mid_boss)


@pytest.fixture(scope="module")
def states() -> pd.DataFrame:
    return replay_states(synthetic_tables(), [0, 90, 180, 239, 240, 270, 299, 300, 329, 330, 360, 500]).set_index(
        "time_s"
    )


def fixture_match_tables(match_id: int) -> BulkTables:
    tables = {
        name: table.to_pandas()
        for name, table in parse_matches(json.loads(FIXTURE.read_text(encoding="utf-8"))).items()
    }
    return BulkTables(
        **{
            name: tables[name][tables[name]["match_id"] == match_id].reset_index(drop=True)
            for name in ("players", "player_stats", "deaths", "objectives", "mid_boss")
        }
    )


@pytest.mark.parametrize("match_id", [143783796, 143787450])
def test_replay_equals_bulk_at_every_snapshot(match_id: int) -> None:
    tables = fixture_match_tables(match_id)
    bulk = bulk_states(tables)

    replay = replay_states(tables, bulk["time_s"])

    pd.testing.assert_frame_equal(replay.reset_index(drop=True), bulk.reset_index(drop=True), check_dtype=False)


def test_every_state_column_one_row_per_time_sorted() -> None:
    replay = replay_states(synthetic_tables(), [300, 0, 300, 90])

    assert list(replay.columns) == ["match_id", *STATE_COLUMNS]
    assert replay["time_s"].tolist() == [0, 90, 300]
    assert (replay["match_id"] == 1).all()


def test_match_starts_with_600_souls_and_level_1_per_player(states: pd.DataFrame) -> None:
    start = states.loc[0]

    assert start[column(HK, StateField.NET_WORTH)] == 600
    assert start[column(HK, StateField.LEVEL)] == 1
    assert start[column(HK, StateField.KILLS)] == 0
    assert start[column(AM, StateField.NET_WORTH)] == 600


def test_gap_without_events_is_a_straight_line(states: pd.DataFrame) -> None:
    halfway = states.loc[90]

    assert halfway[column(HK, StateField.NET_WORTH)] == pytest.approx(1300)
    assert halfway[column(HK, StateField.LEVEL)] == pytest.approx(2.5)
    assert halfway[column(HK, StateField.KILLS)] == pytest.approx(0.5)


def test_kill_souls_and_death_loss_land_at_their_events(states: pd.DataFrame) -> None:
    net_worth = states[column(HK, StateField.NET_WORTH)]

    assert net_worth[270] == pytest.approx(2000 + 1200 * 0.5 + 600 * 0.5 - 200)
    assert net_worth[300] == pytest.approx(2000 + 1200 * 120 / 180 + 600 - 200)
    assert net_worth[299] == pytest.approx(2000 + 1200 * 119 / 180 + 300 - 200)
    assert states.loc[239, column(AM, StateField.NET_WORTH)] == pytest.approx(1500 + 700 * 59 / 180)
    assert states.loc[270, column(AM, StateField.NET_WORTH)] == pytest.approx(1500 + 700 * 0.5 + 300)


def test_death_lowers_net_worth_at_its_second(states: pd.DataFrame) -> None:
    net_worth = states[column(HK, StateField.NET_WORTH)]
    linear_step = 1200 / 180

    assert net_worth[240] - net_worth[239] == pytest.approx(linear_step - 200)


def test_boss_souls_land_at_the_objective(states: pd.DataFrame) -> None:
    net_worth = states[column(HK, StateField.NET_WORTH)]

    assert net_worth[330] - net_worth[329] == pytest.approx(1200 / 180 + 400)


def test_kills_step_at_kill_events_between_snapshots(states: pd.DataFrame) -> None:
    kills = states[column(HK, StateField.KILLS)]

    assert kills[239] == pytest.approx(2)
    assert kills[299] == pytest.approx(2)
    assert kills[300] == pytest.approx(3)


def test_snapshot_values_are_exact(states: pd.DataFrame) -> None:
    snapshot = states.loc[360]

    assert snapshot[column(HK, StateField.NET_WORTH)] == 4000
    assert snapshot[column(HK, StateField.LEVEL)] == 7
    assert snapshot[column(HK, StateField.KILLS)] == 3
    assert states.loc[180, column(AM, StateField.NET_WORTH)] == 1500


def test_times_after_the_last_snapshot_hold_its_values(states: pd.DataFrame) -> None:
    filled = [column(team, field) for team in Team for field in (StateField.NET_WORTH, StateField.LEVEL)]

    pd.testing.assert_series_equal(states.loc[500, filled], states.loc[360, filled], check_names=False)


def test_event_counts_change_at_the_exact_second(states: pd.DataFrame) -> None:
    guardians = states[column(HK, StateField.GUARDIANS)]
    alive = states[column(HK, StateField.ALIVE)]

    assert guardians[329] == 0
    assert guardians[330] == 1
    assert alive[239] == 1
    assert alive[240] == 0


@pytest.mark.parametrize("match_id", [143783796, 143787450])
def test_alive_never_negative_at_any_second(match_id: int) -> None:
    tables = fixture_match_tables(match_id)
    duration = int(tables.player_stats["time_stamp_s"].max())

    replay = replay_states(tables, range(0, duration + 1))

    alive = replay[[column(team, StateField.ALIVE) for team in Team]]
    assert len(replay) == duration + 1
    assert (alive >= 0).all().all()
    assert (alive <= 6).all().all()
