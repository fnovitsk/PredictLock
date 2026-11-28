import json
import os
import random
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from predictlock.ingest.window import Slice, plan_slices, window_end, window_start


@dataclass(frozen=True)
class SliceResult:
    match_ids: list[int]
    read_compressed_bytes: int
    fetched_at: datetime


@dataclass
class IngestState:
    seed: int
    target: int
    slice_length: timedelta
    since: datetime | None
    window_start: datetime
    window_end: datetime
    slices: list[Slice]
    done: dict[str, SliceResult] = field(default_factory=dict)

    def pending(self) -> list[Slice]:
        return [s for s in self.slices if s.key not in self.done]

    def stored_match_ids(self) -> set[int]:
        return {match_id for result in self.done.values() for match_id in result.match_ids}

    def stored_count(self) -> int:
        return len(self.stored_match_ids())

    def matches_plan(self, target: int, slice_length: timedelta, since: datetime | None) -> bool:
        return (self.target, self.slice_length, self.since) == (target, slice_length, since)


class PlanMismatchError(Exception):
    pass


def new_state(
    big_patch_days: Sequence[datetime],
    now: datetime,
    target: int,
    slice_length: timedelta,
    since: datetime | None,
    seed: int | None = None,
) -> IngestState:
    seed = random.SystemRandom().randrange(2**31) if seed is None else seed
    start = window_start(big_patch_days, since)
    end = window_end(now)
    return IngestState(
        seed=seed,
        target=target,
        slice_length=slice_length,
        since=since,
        window_start=start,
        window_end=end,
        slices=plan_slices(start, end, target, seed, slice_length),
    )


def prepare_state(
    path: Path,
    big_patch_days: Sequence[datetime],
    now: datetime,
    target: int,
    slice_length: timedelta,
    since: datetime | None,
) -> IngestState:
    existing = load_state(path)
    if existing is None:
        state = new_state(big_patch_days, now, target, slice_length, since)
        save_state(state, path)
        return state
    if not existing.matches_plan(target, slice_length, since):
        raise PlanMismatchError(
            f"{path} holds a run with target {existing.target}, slice length {existing.slice_length} "
            f"and since {existing.since}. Finish it with the same options, or move the data folder aside."
        )
    return existing


def load_state(path: Path) -> IngestState | None:
    if not path.exists():
        return None
    return _state_from_json(json.loads(path.read_text(encoding="utf-8")))


def save_state(state: IngestState, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(_state_to_json(state), indent=1), encoding="utf-8")
    os.replace(temporary, path)


def _state_to_json(state: IngestState) -> dict[str, Any]:
    return {
        "seed": state.seed,
        "target": state.target,
        "slice_length_s": state.slice_length.total_seconds(),
        "since": state.since.isoformat() if state.since else None,
        "window_start": state.window_start.isoformat(),
        "window_end": state.window_end.isoformat(),
        "slices": [_slice_to_json(s) for s in state.slices],
        "done": {key: _result_to_json(result) for key, result in state.done.items()},
    }


def _state_from_json(data: dict[str, Any]) -> IngestState:
    return IngestState(
        seed=data["seed"],
        target=data["target"],
        slice_length=timedelta(seconds=data["slice_length_s"]),
        since=datetime.fromisoformat(data["since"]) if data["since"] else None,
        window_start=datetime.fromisoformat(data["window_start"]),
        window_end=datetime.fromisoformat(data["window_end"]),
        slices=[_slice_from_json(s) for s in data["slices"]],
        done={key: _result_from_json(result) for key, result in data["done"].items()},
    )


def _slice_to_json(s: Slice) -> dict[str, Any]:
    return {
        "start": s.start.isoformat(),
        "end": s.end.isoformat(),
        "request_from": s.request_from.isoformat(),
        "share": s.share,
    }


def _slice_from_json(data: dict[str, Any]) -> Slice:
    return Slice(
        start=datetime.fromisoformat(data["start"]),
        end=datetime.fromisoformat(data["end"]),
        request_from=datetime.fromisoformat(data["request_from"]),
        share=data["share"],
    )


def _result_to_json(result: SliceResult) -> dict[str, Any]:
    return {
        "match_ids": result.match_ids,
        "read_compressed_bytes": result.read_compressed_bytes,
        "fetched_at": result.fetched_at.isoformat(),
    }


def _result_from_json(data: dict[str, Any]) -> SliceResult:
    return SliceResult(
        match_ids=data["match_ids"],
        read_compressed_bytes=data["read_compressed_bytes"],
        fetched_at=datetime.fromisoformat(data["fetched_at"]),
    )
