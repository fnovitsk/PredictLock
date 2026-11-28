import gzip
import json
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from predictlock.api_client import MatchBatch, MatchQuery
from predictlock.ingest.download import Progress, download
from predictlock.ingest.paths import DataPaths
from predictlock.ingest.state import IngestState, load_state, new_state

BIG_DAYS = [datetime(2026, 11, 10, tzinfo=UTC), datetime(2026, 11, 20, tzinfo=UTC)]
NOW = datetime(2026, 11, 20, 15, tzinfo=UTC)
HOUR = timedelta(hours=1)


class FakeSource:
    def __init__(self, ids_for: Callable[[MatchQuery], list[int]]) -> None:
        self._ids_for = ids_for
        self.queries: list[MatchQuery] = []

    def fetch_matches(self, query: MatchQuery) -> MatchBatch:
        self.queries.append(query)
        lines = [json.dumps({"match_id": match_id}).encode() for match_id in self._ids_for(query)]
        return MatchBatch(lines=lines, read_compressed_bytes=1_000)

    def budget_spent_mb(self) -> float:
        return 0.0


class Interrupted(Exception):
    pass


def ids_by_hour(query: MatchQuery) -> list[int]:
    base = int(query.started_from.timestamp()) // 3600 * 100
    return [base + offset for offset in range(query.limit)]


def make_state(target: int = 6, since: datetime | None = None) -> IngestState:
    return new_state(BIG_DAYS, NOW, target=target, slice_length=HOUR, since=since, seed=1)


def raw_ids(path: Path) -> list[int]:
    with gzip.open(path, "rb") as handle:
        return [json.loads(line)["match_id"] for line in handle]


def test_downloads_every_slice_into_its_own_raw_file(tmp_path: Path) -> None:
    paths = DataPaths(tmp_path)
    source = FakeSource(ids_by_hour)

    state = download(source, paths, make_state(), BIG_DAYS)

    assert len(source.queries) == 3
    assert state.stored_count() == 6
    for s in state.slices:
        assert raw_ids(paths.raw_file(s.key)) == state.done[s.key].match_ids


def test_queries_start_at_the_offset_and_stop_at_the_slice_end(tmp_path: Path) -> None:
    source = FakeSource(ids_by_hour)
    state = make_state()

    download(source, DataPaths(tmp_path), state, BIG_DAYS)

    assert [(q.started_from, q.started_before, q.limit) for q in source.queries] == [
        (s.request_from, s.end, s.share) for s in state.slices
    ]


def test_saves_state_after_every_slice(tmp_path: Path) -> None:
    paths = DataPaths(tmp_path)
    saved_counts: list[int] = []

    def record(_: Progress) -> None:
        saved = load_state(paths.state_file)
        assert saved is not None
        saved_counts.append(len(saved.done))

    download(FakeSource(ids_by_hour), paths, make_state(), BIG_DAYS, record)

    assert saved_counts == [1, 2, 3]


def test_resume_skips_finished_slices(tmp_path: Path) -> None:
    paths = DataPaths(tmp_path)
    calls = 0

    def fail_on_second(query: MatchQuery) -> list[int]:
        nonlocal calls
        calls += 1
        if calls == 2:
            raise Interrupted
        return ids_by_hour(query)

    with pytest.raises(Interrupted):
        download(FakeSource(fail_on_second), paths, make_state(), BIG_DAYS)

    saved = load_state(paths.state_file)
    assert saved is not None
    resumed_source = FakeSource(ids_by_hour)
    state = download(resumed_source, paths, saved, BIG_DAYS)

    assert len(resumed_source.queries) == 2
    assert state.stored_count() == 6


def test_skips_matches_already_stored(tmp_path: Path) -> None:
    paths = DataPaths(tmp_path)

    state = download(FakeSource(lambda _: [7, 8, 7]), paths, make_state(since=BIG_DAYS[1]), BIG_DAYS)

    first, *rest = state.slices
    assert state.done[first.key].match_ids == [7, 8]
    assert all(state.done[s.key].match_ids == [] for s in rest)
    assert all(not paths.raw_file(s.key).exists() for s in rest)


def test_reports_progress(tmp_path: Path) -> None:
    reports: list[Progress] = []

    download(FakeSource(ids_by_hour), DataPaths(tmp_path), make_state(), BIG_DAYS, reports.append)

    assert [(r.slices_done, r.slices_total, r.new_matches, r.stored_matches) for r in reports] == [
        (1, 3, 2, 2),
        (2, 3, 2, 4),
        (3, 3, 2, 6),
    ]


def test_extends_to_the_previous_big_day_when_short(tmp_path: Path) -> None:
    paths = DataPaths(tmp_path)
    window_start = BIG_DAYS[1]

    def one_per_slice_after_patch(query: MatchQuery) -> list[int]:
        ids = ids_by_hour(query)
        return ids[:1] if query.started_from >= window_start else ids

    state = download(FakeSource(one_per_slice_after_patch), paths, make_state(target=6), BIG_DAYS)

    assert state.window_start == BIG_DAYS[0]
    assert state.stored_count() >= 6
    assert load_state(paths.state_file) == state


def test_does_not_extend_when_since_is_given(tmp_path: Path) -> None:
    state = make_state(target=6, since=BIG_DAYS[1])

    download(FakeSource(lambda q: ids_by_hour(q)[:1]), DataPaths(tmp_path), state, BIG_DAYS)

    assert state.window_start == BIG_DAYS[1]
    assert state.stored_count() == 3


def test_stops_when_no_earlier_big_day_exists(tmp_path: Path) -> None:
    state = new_state(BIG_DAYS[:1], datetime(2026, 11, 10, 15, tzinfo=UTC), 6, HOUR, None, seed=1)

    download(FakeSource(lambda _: []), DataPaths(tmp_path), state, BIG_DAYS[:1])

    assert state.stored_count() == 0
    assert state.pending() == []
