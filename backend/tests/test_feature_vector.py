import pandas as pd
import pytest

from predictlock.features.state import STATE_COLUMNS, TIME_COLUMN, StateField, state_column
from predictlock.features.vector import (
    FEATURE_NAMES,
    GAME_TIME,
    NET_WORTH_LEAD_SHARE,
    diff_feature,
    features_from_state,
)
from predictlock.teams import Team


def states(hidden_king: dict[StateField, int], archmother: dict[StateField, int], time_s: int = 600) -> pd.DataFrame:
    row: dict[str, int] = {column: 0 for column in STATE_COLUMNS}
    row[TIME_COLUMN] = time_s
    for field, value in hidden_king.items():
        row[state_column(Team.HIDDEN_KING, field)] = value
    for field, value in archmother.items():
        row[state_column(Team.ARCHMOTHER, field)] = value
    return pd.DataFrame([row])


def swapped(frame: pd.DataFrame) -> pd.DataFrame:
    renames = {}
    for field in StateField:
        renames[state_column(Team.HIDDEN_KING, field)] = state_column(Team.ARCHMOTHER, field)
        renames[state_column(Team.ARCHMOTHER, field)] = state_column(Team.HIDDEN_KING, field)
    return frame.rename(columns=renames)


def test_features_come_back_in_feature_name_order() -> None:
    features = features_from_state(states({}, {}))

    assert tuple(features.columns) == FEATURE_NAMES
    assert len(FEATURE_NAMES) == len(set(FEATURE_NAMES))


def test_differences_are_from_hidden_kings_side() -> None:
    features = features_from_state(
        states({StateField.NET_WORTH: 30_000, StateField.KILLS: 7}, {StateField.NET_WORTH: 20_000, StateField.KILLS: 9})
    ).iloc[0]

    assert features[diff_feature(StateField.NET_WORTH)] == 10_000
    assert features[diff_feature(StateField.KILLS)] == -2
    assert features[NET_WORTH_LEAD_SHARE] == pytest.approx(0.2)
    assert features[GAME_TIME] == 600


def test_swapping_the_teams_flips_every_difference() -> None:
    frame = states(
        {field: 3 + index for index, field in enumerate(StateField)},
        {field: 10 - index for index, field in enumerate(StateField)},
    )
    features = features_from_state(frame).iloc[0]
    mirrored = features_from_state(swapped(frame)).iloc[0]

    for name in FEATURE_NAMES:
        expected = features[name] if name == GAME_TIME else -features[name]
        assert mirrored[name] == pytest.approx(expected)


def test_lead_share_is_zero_when_neither_team_has_souls() -> None:
    features = features_from_state(states({}, {})).iloc[0]

    assert features[NET_WORTH_LEAD_SHARE] == 0.0


def test_features_keep_the_state_index() -> None:
    frame = pd.concat([states({}, {}, 300), states({}, {}, 600)]).set_axis([10, 20])

    assert list(features_from_state(frame).index) == [10, 20]
