import json
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from predictlock.features.state import StateField
from predictlock.features.vector import diff_feature
from predictlock.model.train import ModelKind
from predictlock.replay.source import ReplayMatch, replay_match
from predictlock.replay.timeline import GRID_STEP_S, Timeline, build_timeline, upgrade_level
from predictlock.teams import Team

FIXTURE = Path(__file__).parent / "fixtures" / "bulk_matches.json"
MATCHES = {match["match_id"]: match for match in json.loads(FIXTURE.read_text(encoding="utf-8"))}
MATCH_ID = 143783796
OBJECTIVE_FIELDS = (StateField.GUARDIANS, StateField.WALKERS, StateField.BASE_GUARDIANS, StateField.SHRINES)


class ObjectiveModel:
    kind = ModelKind.LOGISTIC

    def predict_p_hidden_king_win(self, features: pd.DataFrame) -> np.ndarray:
        lead = sum(features[diff_feature(field)] for field in OBJECTIVE_FIELDS)
        return (1 / (1 + np.exp(-0.5 * lead))).to_numpy()


@pytest.fixture(scope="module")
def replay() -> ReplayMatch:
    return replay_match(MATCHES[MATCH_ID])


@pytest.fixture(scope="module")
def timeline(replay: ReplayMatch) -> Timeline:
    return build_timeline(replay, ObjectiveModel(), "logistic-test")


def probabilities(timeline: Timeline) -> pd.Series:
    return pd.Series({point.time_s: point.p_hidden_king_win for point in timeline.points})


def test_match_details_come_from_the_match_row(timeline: Timeline) -> None:
    assert timeline.match_id == MATCH_ID
    assert timeline.duration_s == 1932
    assert timeline.winning_team is Team.HIDDEN_KING
    assert timeline.leaver_count == 0
    assert timeline.model_version == "logistic-test"
    assert timeline.start_time == datetime(2026, 11, 26, 1, 34, 55, tzinfo=UTC)


def test_snapshot_times_are_listed(timeline: Timeline) -> None:
    assert timeline.snapshot_times == [180, 360, 1932]


def test_points_run_from_start_to_end_on_the_grid(timeline: Timeline) -> None:
    times = [point.time_s for point in timeline.points]

    assert times == sorted(set(times))
    assert times[0] == 0
    assert times[-1] == 1932
    assert set(range(0, 1932, GRID_STEP_S)) <= set(times)


def test_every_event_second_and_the_second_before_are_points(timeline: Timeline, replay: ReplayMatch) -> None:
    times = {point.time_s for point in timeline.points}
    events = {
        *replay.tables.deaths["game_time_s"].astype(int),
        *replay.tables.objectives["destroyed_time_s"].dropna().astype(int),
        *replay.tables.mid_boss["destroyed_time_s"].astype(int),
    }

    assert events <= times
    assert {second - 1 for second in events} <= times


def test_probabilities_are_valid(timeline: Timeline) -> None:
    values = probabilities(timeline)

    assert ((values >= 0) & (values <= 1)).all()


def test_hidden_king_objective_raises_its_probability_at_that_second(timeline: Timeline) -> None:
    values = probabilities(timeline)

    assert values[437] > values[436]
    assert values[613] < values[612]


def test_objective_markers_match_the_destroyed_objectives(timeline: Timeline) -> None:
    markers = timeline.objectives

    assert len(markers) == 17
    assert [marker.time_s for marker in markers] == sorted(marker.time_s for marker in markers)
    first = markers[0]
    assert (first.time_s, first.objective, first.tier, first.destroyer_team) == (
        437,
        "Tier1Lane3",
        StateField.GUARDIANS.value,
        Team.HIDDEN_KING,
    )
    assert markers[-1].objective == "Core"
    assert markers[-1].tier == "patron"
    assert {marker.tier for marker in markers} == {
        "guardians",
        "walkers",
        "base_guardians",
        "shrines",
        "patron_phase_1",
        "patron",
    }


def test_mid_boss_markers_keep_the_stolen_rejuvenator(timeline: Timeline) -> None:
    assert [(marker.time_s, marker.team_killed, marker.team_claimed) for marker in timeline.mid_boss] == [
        (1178, Team.HIDDEN_KING, Team.HIDDEN_KING),
        (1681, Team.ARCHMOTHER, Team.HIDDEN_KING),
    ]


def test_match_without_mid_boss_kills_has_no_markers() -> None:
    timeline = build_timeline(replay_match(MATCHES[143787450]), ObjectiveModel(), "logistic-test")

    assert timeline.mid_boss == []
    assert timeline.winning_team is Team.ARCHMOTHER
    assert timeline.leaver_count == 2


def test_players_come_hidden_king_first_then_by_slot_with_final_stats(timeline: Timeline, replay: ReplayMatch) -> None:
    players = timeline.players

    assert len(players) == len(replay.tables.players)
    assert [player.team for player in players[:6]] == [Team.HIDDEN_KING] * 6
    assert [player.team for player in players[6:]] == [Team.ARCHMOTHER] * 6
    assert [player.slot for player in players[:6]] == sorted(player.slot for player in players[:6])
    first = replay.tables.players.set_index("player_slot").loc[players[0].slot]
    assert (players[0].hero_id, players[0].kills, players[0].deaths, players[0].level) == (
        first.hero_id,
        first.kills,
        first.deaths,
        first.player_level,
    )


def test_kills_are_deaths_by_enemy_heroes_in_time_order(timeline: Timeline, replay: ReplayMatch) -> None:
    deaths = replay.tables.deaths
    by_heroes = deaths[deaths["by_enemy_hero"]]

    assert len(timeline.kills) == len(by_heroes)
    assert [kill.time_s for kill in timeline.kills] == sorted(kill.time_s for kill in timeline.kills)
    slots = {player.slot for player in timeline.players}
    assert all(kill.victim_slot in slots and kill.killer_slot in slots for kill in timeline.kills)
    assert {(kill.time_s, kill.victim_slot) for kill in timeline.kills} == set(
        zip(by_heroes["game_time_s"].astype(int), by_heroes["victim_slot"].astype(int), strict=True)
    )


def test_player_series_cover_every_player_on_the_series_times(timeline: Timeline) -> None:
    times = timeline.series_times

    assert times[0] == 0 and times[-1] == timeline.duration_s
    assert set(timeline.snapshot_times) <= set(times)
    assert [series.slot for series in timeline.player_series] == [player.slot for player in timeline.players]
    for series in timeline.player_series:
        assert len(series.net_worth) == len(times)
        for values in (
            series.kills,
            series.deaths,
            series.level,
            series.player_damage,
            series.player_healing,
            series.last_hits,
            series.denies,
            series.objective_damage,
        ):
            assert len(values) == len(times)
            assert values == sorted(values)


def test_player_series_start_fresh_and_end_at_the_final_snapshot(timeline: Timeline, replay: ReplayMatch) -> None:
    stats = replay.tables.player_stats
    last = stats[stats["time_stamp_s"] == stats["time_stamp_s"].max()].set_index("player_slot")
    index = timeline.series_times.index(int(stats["time_stamp_s"].max()))
    for series in timeline.player_series:
        assert (series.net_worth[0], series.level[0], series.kills[0]) == (600, 1, 0)
        final = last.loc[series.slot]
        assert series.net_worth[index] == final["net_worth"]
        assert (series.kills[index], series.deaths[index], series.assists[index]) == (
            final["kills"],
            final["deaths"],
            final["assists"],
        )


def test_player_kills_step_at_their_own_kills(timeline: Timeline, replay: ReplayMatch) -> None:
    deaths = replay.tables.deaths
    series = max(timeline.player_series, key=lambda candidate: candidate.kills[-1])
    first_kill = int(deaths.loc[deaths["by_enemy_hero"] & (deaths["killer_slot"] == series.slot), "game_time_s"].min())
    before = [kills for time, kills in zip(timeline.series_times, series.kills, strict=True) if time < first_kill]

    assert set(before) == {0}


def test_swings_carry_the_kills_and_objectives_inside_them(timeline: Timeline) -> None:
    for swing in timeline.swings:
        assert swing.start_s < swing.end_s
        inside = [kill for kill in timeline.kills if swing.start_s - 5 <= kill.time_s <= swing.end_s + 5]
        assert sum(swing.kills.values()) == len(inside)
        assert all(swing.start_s - 5 <= marker.time_s <= swing.end_s + 5 for marker in swing.objectives)


def test_last_hits_end_at_the_games_count_and_snapshot_stats_at_their_last_values(
    timeline: Timeline, replay: ReplayMatch
) -> None:
    players = replay.tables.players.set_index("player_slot")
    stats = replay.tables.player_stats
    last = stats[stats["time_stamp_s"] == stats["time_stamp_s"].max()].set_index("player_slot")
    for series in timeline.player_series:
        assert series.last_hits[0] == 0
        assert series.last_hits[-1] == players.loc[series.slot, "last_hits"]
        assert series.denies[-1] == last.loc[series.slot, "denies"]
        assert series.objective_damage[-1] == last.loc[series.slot, "boss_damage"]


@pytest.mark.parametrize(("upgrade_info", "level"), [(0, 0), (1 << 16, 0), (3 << 16, 1), (7 << 16, 2), (15 << 16, 3)])
def test_upgrade_level_counts_the_bits_past_the_unlock(upgrade_info: int, level: int) -> None:
    assert upgrade_level(upgrade_info) == level


def test_item_events_hold_every_purchase_in_time_order(timeline: Timeline, replay: ReplayMatch) -> None:
    events = timeline.item_events
    raw = MATCHES[MATCH_ID]["players"]

    assert len(events) == sum(len(player.get("items", [])) for player in raw)
    assert [event.time_s for event in events] == sorted(event.time_s for event in events)
    assert {event.slot for event in events} <= {player.slot for player in timeline.players}
    assert all(event.sold_s is None or event.sold_s >= event.time_s for event in events)
    assert all(0 <= event.level <= 3 for event in events)
