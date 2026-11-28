from datetime import UTC, datetime, timedelta

import pytest

from predictlock.api_client import PatchNote
from predictlock.ingest.window import (
    patches_since,
    plan_slices,
    previous_big_day,
    window_end,
    window_start,
)

BIG_DAYS = [
    datetime(2026, 5, 22, 21, 51, 2, tzinfo=UTC),
    datetime(2026, 9, 29, 20, 25, 11, tzinfo=UTC),
    datetime(2026, 4, 30, 23, 45, 43, tzinfo=UTC),
]
START = datetime(2026, 11, 20, 0, tzinfo=UTC)


def test_window_starts_at_latest_big_day() -> None:
    assert window_start(BIG_DAYS) == datetime(2026, 9, 29, 20, 25, 11, tzinfo=UTC)


def test_since_overrides_big_days() -> None:
    since = datetime(2026, 10, 30, tzinfo=UTC)

    assert window_start(BIG_DAYS, since) == since


def test_window_start_needs_a_timezone() -> None:
    with pytest.raises(ValueError):
        window_start(BIG_DAYS, datetime(2026, 10, 30))


def test_window_start_needs_big_days_without_since() -> None:
    with pytest.raises(ValueError):
        window_start([])


def test_window_ends_twelve_hours_before_now() -> None:
    assert window_end(datetime(2026, 11, 27, 18, tzinfo=UTC)) == datetime(2026, 11, 27, 6, tzinfo=UTC)


def test_previous_big_day_falls_back_one_patch() -> None:
    latest = window_start(BIG_DAYS)

    assert previous_big_day(BIG_DAYS, latest) == datetime(2026, 5, 22, 21, 51, 2, tzinfo=UTC)


def test_previous_big_day_is_none_before_the_first() -> None:
    assert previous_big_day(BIG_DAYS, datetime(2026, 1, 1, tzinfo=UTC)) is None


def test_slices_are_consecutive_hours() -> None:
    slices = plan_slices(START, START + timedelta(hours=3), target=30, seed=1)

    assert [(s.start, s.end) for s in slices] == [
        (START, START + timedelta(hours=1)),
        (START + timedelta(hours=1), START + timedelta(hours=2)),
        (START + timedelta(hours=2), START + timedelta(hours=3)),
    ]


def test_partial_last_slice_is_dropped() -> None:
    slices = plan_slices(START, START + timedelta(hours=2, minutes=59), target=10, seed=1)

    assert len(slices) == 2


def test_each_slice_gets_the_rounded_up_share() -> None:
    slices = plan_slices(START, START + timedelta(hours=3), target=10, seed=1)

    assert {s.share for s in slices} == {4}


def test_custom_slice_length() -> None:
    slices = plan_slices(START, START + timedelta(days=2), target=10, seed=1, slice_length=timedelta(days=1))

    assert [s.start for s in slices] == [START, START + timedelta(days=1)]


def test_window_shorter_than_a_slice_is_rejected() -> None:
    with pytest.raises(ValueError):
        plan_slices(START, START + timedelta(minutes=59), target=10, seed=1)


def test_request_starts_inside_the_first_ninety_percent_of_the_slice() -> None:
    slices = plan_slices(START, START + timedelta(days=7), target=10_000, seed=1)

    for s in slices:
        assert s.start <= s.request_from < s.start + timedelta(minutes=54)


def test_offsets_vary_between_slices() -> None:
    slices = plan_slices(START, START + timedelta(days=1), target=100, seed=1)

    assert len({s.request_from - s.start for s in slices}) > 12


def test_offsets_repeat_for_the_same_seed() -> None:
    end = START + timedelta(hours=24)

    assert plan_slices(START, end, 100, seed=7) == plan_slices(START, end, 100, seed=7)
    assert plan_slices(START, end, 100, seed=7) != plan_slices(START, end, 100, seed=8)


def test_offsets_do_not_depend_on_the_window_length() -> None:
    short = plan_slices(START, START + timedelta(hours=2), 100, seed=3)
    long = plan_slices(START, START + timedelta(hours=5), 100, seed=3)

    assert [s.request_from for s in short] == [s.request_from for s in long[:2]]


def test_slice_key_is_a_safe_file_name() -> None:
    [first] = plan_slices(START, START + timedelta(hours=1), 10, seed=1)

    assert first.key == "20261120T000000Z"


def test_patches_since_window_start_in_date_order() -> None:
    notes = [
        PatchNote("Minor Update - 11-26-2026", datetime(2026, 11, 26, tzinfo=UTC), "a"),
        PatchNote("Old", datetime(2026, 9, 1, tzinfo=UTC), "b"),
        PatchNote("Halloween 2026 + Gameplay Update", datetime(2026, 10, 30, tzinfo=UTC), "c"),
    ]

    result = patches_since(notes, datetime(2026, 9, 29, tzinfo=UTC))

    assert [note.title for note in result] == ["Halloween 2026 + Gameplay Update", "Minor Update - 11-26-2026"]
