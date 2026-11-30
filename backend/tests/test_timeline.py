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
from predictlock.replay.timeline import GRID_STEP_S, Timeline, build_timeline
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
