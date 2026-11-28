from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from predictlock.ingest.state import (
    PlanMismatchError,
    SliceResult,
    load_state,
    new_state,
    prepare_state,
    save_state,
)

BIG_DAYS = [datetime(2026, 11, 20, tzinfo=UTC)]
NOW = datetime(2026, 11, 21, 12, tzinfo=UTC)
HOUR = timedelta(hours=1)


def test_new_state_plans_the_window() -> None:
    state = new_state(BIG_DAYS, NOW, target=48, slice_length=HOUR, since=None, seed=5)

    assert state.window_start == BIG_DAYS[0]
    assert state.window_end == datetime(2026, 11, 21, tzinfo=UTC)
    assert len(state.slices) == 24
    assert state.slices[0].share == 2
    assert state.pending() == state.slices


def test_state_round_trips_through_json(tmp_path: Path) -> None:
    path = tmp_path / "ingest" / "state.json"
    state = new_state(BIG_DAYS, NOW, 48, HOUR, since=datetime(2026, 11, 20, 6, tzinfo=UTC), seed=5)
    state.done[state.slices[0].key] = SliceResult([1, 2], 1_000, NOW)

    save_state(state, path)

    assert load_state(path) == state


def test_load_state_is_none_without_a_file(tmp_path: Path) -> None:
    assert load_state(tmp_path / "state.json") is None


def test_stored_match_ids_cover_every_finished_slice() -> None:
    state = new_state(BIG_DAYS, NOW, 48, HOUR, None, seed=5)
    state.done[state.slices[0].key] = SliceResult([1, 2], 0, NOW)
    state.done[state.slices[1].key] = SliceResult([3], 0, NOW)

    assert state.stored_match_ids() == {1, 2, 3}
    assert state.stored_count() == 3
    assert state.pending() == state.slices[2:]


def test_prepare_state_creates_and_saves_a_new_plan(tmp_path: Path) -> None:
    path = tmp_path / "state.json"

    state = prepare_state(path, BIG_DAYS, NOW, 48, HOUR, None)

    assert load_state(path) == state


def test_prepare_state_resumes_the_saved_plan(tmp_path: Path) -> None:
    path = tmp_path / "state.json"
    first = prepare_state(path, BIG_DAYS, NOW, 48, HOUR, None)

    later = prepare_state(path, BIG_DAYS, NOW + timedelta(days=3), 48, HOUR, None)

    assert later == first


def test_prepare_state_rejects_a_different_plan(tmp_path: Path) -> None:
    path = tmp_path / "state.json"
    prepare_state(path, BIG_DAYS, NOW, 48, HOUR, None)

    with pytest.raises(PlanMismatchError):
        prepare_state(path, BIG_DAYS, NOW, 100, HOUR, None)
