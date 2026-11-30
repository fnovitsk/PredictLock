import json
from pathlib import Path

import pandas as pd
import pytest

from predictlock.features.bulk import BulkTables, bulk_states
from predictlock.features.state import STATE_COLUMNS, StateField, objective_field, state_column
from predictlock.ingest.parse import parse_matches
from predictlock.ingest.schemas import TABLES
from predictlock.teams import Team, opponent

FIXTURE = Path(__file__).parent / "fixtures" / "bulk_matches.json"
HIDDEN_KING_WIN = 143783796
HIDDEN_KING_SLOTS = range(1, 7)
ARCHMOTHER_SLOTS = range(7, 13)


def column(team: Team, field: StateField) -> str:
    return state_column(team, field)


@pytest.fixture(scope="module")
def fixture_tables() -> BulkTables:
    tables = parse_matches(json.loads(FIXTURE.read_text(encoding="utf-8")))
    return BulkTables(
        players=tables["players"].to_pandas(),
        player_stats=tables["player_stats"].to_pandas(),
        deaths=tables["deaths"].to_pandas(),
        objectives=tables["objectives"].to_pandas(),
        mid_boss=tables["mid_boss"].to_pandas(),
    )


@pytest.fixture(scope="module")
def fixture_states(fixture_tables: BulkTables) -> pd.DataFrame:
    return bulk_states(fixture_tables)


def synthetic_tables() -> BulkTables:
    players = pd.DataFrame(
        {
            "match_id": 1,
            "player_slot": list(range(1, 13)),
            "team": [Team.HIDDEN_KING.value] * 6 + [Team.ARCHMOTHER.value] * 6,
        }
    )
    player_stats = pd.DataFrame(
        [
            {"match_id": 1, "player_slot": slot, "time_stamp_s": time, "net_worth": slot * 100, "kills": 1, "level": 2}
            for slot in range(1, 13)
            for time in (300, 600)
        ]
    )
    deaths = pd.DataFrame(
        {
            "match_id": [1, 1],
            "victim_slot": [1, 7],
            "game_time_s": [290, 280],
            "death_duration_s": [20, 20],
        }
    )
    objectives = pd.DataFrame(
        {
            "match_id": 1,
            "objective": ["Tier1Lane1", "Tier2Lane3", "TitanShieldGenerator1", "Titan", "Core"],
            "destroyer_team": ["hidden_king", "hidden_king", "archmother", None, "hidden_king"],
            "destroyed_time_s": [250, 600, 650, None, 500],
        }
    )
    mid_boss = pd.DataFrame(
        {"match_id": [1], "destroyed_time_s": [400], "team_killed": ["archmother"], "team_claimed": ["hidden_king"]}
    )
    return BulkTables(players, player_stats, deaths, objectives, mid_boss)


@pytest.fixture(scope="module")
def synthetic_states() -> pd.DataFrame:
    return bulk_states(synthetic_tables()).set_index("time_s")


def test_one_row_per_match_snapshot_with_every_state_column(
    fixture_states: pd.DataFrame, fixture_tables: BulkTables
) -> None:
    snapshots = fixture_tables.player_stats[["match_id", "time_stamp_s"]].drop_duplicates()

    assert list(fixture_states.columns) == ["match_id", *STATE_COLUMNS]
    assert len(fixture_states) == len(snapshots)
    assert not fixture_states.isna().any().any()


def test_state_columns_use_new_team_names_only() -> None:
    names = " ".join(STATE_COLUMNS)

    assert "amber" not in names
    assert "sapphire" not in names


def test_snapshot_totals_sum_each_team(fixture_states: pd.DataFrame, fixture_tables: BulkTables) -> None:
    stats = fixture_tables.player_stats.merge(fixture_tables.players[["match_id", "player_slot", "team"]])
    expected = stats.groupby(["match_id", "time_stamp_s", "team"])[["net_worth", "kills", "level"]].sum()

    for row in fixture_states.itertuples():
        for team in Team:
            totals = expected.loc[(row.match_id, row.time_s, team.value)]
            assert getattr(row, column(team, StateField.NET_WORTH)) == totals["net_worth"]
            assert getattr(row, column(team, StateField.KILLS)) == totals["kills"]
            assert getattr(row, column(team, StateField.LEVEL)) == totals["level"]


def test_player_dead_until_respawn_in_fixture(fixture_states: pd.DataFrame, fixture_tables: BulkTables) -> None:
    players = fixture_tables.players.set_index(["match_id", "player_slot"])
    team = Team(players.loc[(HIDDEN_KING_WIN, 2), "team"])
    final = fixture_states[(fixture_states.match_id == HIDDEN_KING_WIN) & (fixture_states.time_s == 1932)].iloc[0]

    assert final[column(team, StateField.ALIVE)] == 5
    assert final[column(opponent(team), StateField.ALIVE)] == 6


def test_stolen_rejuvenator_counts_for_the_claiming_team(fixture_states: pd.DataFrame) -> None:
    final = fixture_states[(fixture_states.match_id == HIDDEN_KING_WIN) & (fixture_states.time_s == 1932)].iloc[0]
    middle = fixture_states[(fixture_states.match_id == HIDDEN_KING_WIN) & (fixture_states.time_s == 360)].iloc[0]

    assert final[column(Team.HIDDEN_KING, StateField.MID_BOSS_CLAIMS)] == 2
    assert final[column(Team.ARCHMOTHER, StateField.MID_BOSS_CLAIMS)] == 0
    assert middle[column(Team.HIDDEN_KING, StateField.MID_BOSS_CLAIMS)] == 0


def test_fixture_objective_counts_match_destroyed_objectives(
    fixture_states: pd.DataFrame, fixture_tables: BulkTables
) -> None:
    objectives = fixture_tables.objectives.assign(field=fixture_tables.objectives["objective"].map(objective_field))

    for row in fixture_states.itertuples():
        for team in Team:
            for field in dict.fromkeys(objectives["field"].dropna()):
                expected = (
                    (objectives.match_id == row.match_id)
                    & (objectives.destroyer_team == team.value)
                    & (objectives.field == field)
                    & (objectives.destroyed_time_s <= row.time_s)
                ).sum()
                assert getattr(row, column(team, field)) == expected


def test_alive_counts_deaths_from_start_until_respawn(synthetic_states: pd.DataFrame) -> None:
    assert synthetic_states.loc[300, column(Team.HIDDEN_KING, StateField.ALIVE)] == 5
    assert synthetic_states.loc[300, column(Team.ARCHMOTHER, StateField.ALIVE)] == 6
    assert synthetic_states.loc[600, column(Team.HIDDEN_KING, StateField.ALIVE)] == 6


def test_overlapping_deaths_end_at_the_next_death() -> None:
    tables = synthetic_tables()
    deaths = pd.DataFrame(
        {
            "match_id": [1, 1, 1],
            "victim_slot": [2, 2, 3],
            "game_time_s": [250, 280, 295],
            "death_duration_s": [40, 30, 5],
        }
    )
    states = bulk_states(BulkTables(tables.players, tables.player_stats, deaths, tables.objectives, tables.mid_boss))
    at_300 = states.set_index("time_s").loc[300]

    assert at_300[column(Team.HIDDEN_KING, StateField.ALIVE)] == 5


def test_objectives_count_by_destroyer_and_tier_up_to_time(synthetic_states: pd.DataFrame) -> None:
    assert synthetic_states.loc[300, column(Team.HIDDEN_KING, StateField.GUARDIANS)] == 1
    assert synthetic_states.loc[300, column(Team.HIDDEN_KING, StateField.WALKERS)] == 0
    assert synthetic_states.loc[600, column(Team.HIDDEN_KING, StateField.WALKERS)] == 1
    assert synthetic_states.loc[600, column(Team.ARCHMOTHER, StateField.SHRINES)] == 0
    assert synthetic_states.loc[600, column(Team.ARCHMOTHER, StateField.GUARDIANS)] == 0


def test_standing_objectives_and_core_are_not_counted(synthetic_states: pd.DataFrame) -> None:
    for team in Team:
        assert synthetic_states.loc[600, column(team, StateField.PATRON_PHASE_1)] == 0


def test_mid_boss_claims_count_from_kill_time(synthetic_states: pd.DataFrame) -> None:
    assert synthetic_states.loc[300, column(Team.HIDDEN_KING, StateField.MID_BOSS_CLAIMS)] == 0
    assert synthetic_states.loc[600, column(Team.HIDDEN_KING, StateField.MID_BOSS_CLAIMS)] == 1
    assert synthetic_states.loc[600, column(Team.ARCHMOTHER, StateField.MID_BOSS_CLAIMS)] == 0


def test_snapshot_totals_in_synthetic_match(synthetic_states: pd.DataFrame) -> None:
    assert synthetic_states.loc[300, column(Team.HIDDEN_KING, StateField.NET_WORTH)] == sum(HIDDEN_KING_SLOTS) * 100
    assert synthetic_states.loc[300, column(Team.ARCHMOTHER, StateField.NET_WORTH)] == sum(ARCHMOTHER_SLOTS) * 100
    assert synthetic_states.loc[600, column(Team.ARCHMOTHER, StateField.KILLS)] == 6


def test_objective_field_maps_lane_numbers_to_tiers() -> None:
    assert objective_field("Tier1Lane4") is StateField.GUARDIANS
    assert objective_field("BarrackBossLane1") is StateField.BASE_GUARDIANS
    assert objective_field("TitanShieldGenerator2") is StateField.SHRINES
    assert objective_field("Titan") is StateField.PATRON_PHASE_1
    assert objective_field("Core") is None


def test_empty_tables_give_an_empty_state_table() -> None:
    empty = {name: TABLES[name].empty_table().to_pandas() for name in TABLES}
    states = bulk_states(
        BulkTables(empty["players"], empty["player_stats"], empty["deaths"], empty["objectives"], empty["mid_boss"])
    )

    assert states.empty
    assert list(states.columns) == ["match_id", *STATE_COLUMNS]
