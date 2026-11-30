import random

import pandas as pd
import pytest

from predictlock.model.split import time_split


def dataset(matches: int = 20) -> pd.DataFrame:
    order = list(range(matches))
    random.Random(7).shuffle(order)
    rows = [
        {
            "match_id": 1000 + position,
            "start_time": pd.Timestamp("2026-11-01", tz="UTC") + pd.Timedelta(hours=hour),
            "time_s": time_s,
        }
        for position, hour in enumerate(order)
        for time_s in range(180, 180 * (2 + position % 3), 180)
    ]
    return pd.DataFrame(rows)


def test_sets_have_the_expected_match_counts() -> None:
    split = time_split(dataset())

    assert split.match_counts() == {"train": 14, "calibration": 3, "test": 3}


def test_no_match_is_in_two_sets_and_no_row_is_lost() -> None:
    data = dataset()
    split = time_split(data)
    sets = [set(split.train.match_id), set(split.calibration.match_id), set(split.test.match_id)]

    assert not sets[0] & sets[1] and not sets[0] & sets[2] and not sets[1] & sets[2]
    assert len(split.train) + len(split.calibration) + len(split.test) == len(data)


def test_sets_follow_start_time_order() -> None:
    split = time_split(dataset())

    assert split.train.start_time.max() < split.calibration.start_time.min()
    assert split.calibration.start_time.max() < split.test.start_time.min()


def test_boundaries_are_the_first_start_of_each_set() -> None:
    split = time_split(dataset())

    assert split.boundaries() == {
        "train_start": "2026-11-01T00:00:00+00:00",
        "calibration_start": "2026-11-01T14:00:00+00:00",
        "test_start": "2026-11-01T17:00:00+00:00",
        "test_end": "2026-11-01T19:00:00+00:00",
    }


@pytest.mark.parametrize(("train", "calibration"), [(0.0, 0.15), (0.7, 0.0), (0.85, 0.15), (0.9, 0.2)])
def test_shares_must_leave_room_for_every_set(train: float, calibration: float) -> None:
    with pytest.raises(ValueError):
        time_split(dataset(), train, calibration)
