import gzip
import json
import os
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol

from predictlock.api_client import MatchBatch, MatchQuery
from predictlock.ingest.paths import DataPaths
from predictlock.ingest.state import IngestState, SliceResult, save_state
from predictlock.ingest.window import Slice, plan_slices, previous_big_day


class MatchSource(Protocol):
    def fetch_matches(self, query: MatchQuery) -> MatchBatch: ...

    def budget_spent_mb(self) -> float: ...


@dataclass(frozen=True)
class Progress:
    slice_key: str
    slices_done: int
    slices_total: int
    new_matches: int
    stored_matches: int
    budget_spent_mb: float


def download(
    source: MatchSource,
    paths: DataPaths,
    state: IngestState,
    big_patch_days: Sequence[datetime],
    report: Callable[[Progress], None] = lambda _: None,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> IngestState:
    known = state.stored_match_ids()
    while True:
        for pending in state.pending():
            result = _fetch_slice(source, paths, pending, known, now())
            known.update(result.match_ids)
            state.done[pending.key] = result
            save_state(state, paths.state_file)
            report(_progress(state, pending, result, len(known), source))
        if len(known) >= state.target or not _extend_window(state, big_patch_days, len(known)):
            return state
        save_state(state, paths.state_file)


def _fetch_slice(
    source: MatchSource, paths: DataPaths, pending: Slice, known: set[int], fetched_at: datetime
) -> SliceResult:
    batch = source.fetch_matches(MatchQuery(pending.request_from, pending.end, pending.share))
    lines, match_ids = _new_matches(batch.lines, known)
    if lines:
        _write_raw(paths.raw_file(pending.key), lines)
    return SliceResult(match_ids=match_ids, read_compressed_bytes=batch.read_compressed_bytes, fetched_at=fetched_at)


def _new_matches(lines: Iterable[bytes], known: set[int]) -> tuple[list[bytes], list[int]]:
    kept_lines: list[bytes] = []
    kept_ids: list[int] = []
    for line in lines:
        match_id = int(json.loads(line)["match_id"])
        if match_id in known or match_id in kept_ids:
            continue
        kept_lines.append(line)
        kept_ids.append(match_id)
    return kept_lines, kept_ids


def _write_raw(path: Path, lines: list[bytes]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    with gzip.open(temporary, "wb") as handle:
        for line in lines:
            handle.write(line + b"\n")
    os.replace(temporary, path)


def _extend_window(state: IngestState, big_patch_days: Sequence[datetime], stored: int) -> bool:
    if state.since is not None:
        return False
    earlier = previous_big_day(big_patch_days, state.window_start)
    if earlier is None:
        return False
    extra = plan_slices(earlier, state.window_start, state.target - stored, state.seed, state.slice_length)
    state.slices = extra + state.slices
    state.window_start = earlier
    return True


def _progress(state: IngestState, done: Slice, result: SliceResult, stored: int, source: MatchSource) -> Progress:
    return Progress(
        slice_key=done.key,
        slices_done=len(state.done),
        slices_total=len(state.slices),
        new_matches=len(result.match_ids),
        stored_matches=stored,
        budget_spent_mb=source.budget_spent_mb(),
    )
