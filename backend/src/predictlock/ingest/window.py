import math
import random
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

from predictlock.api_client import PatchNote

BULK_DATA_LAG = timedelta(hours=12)
DEFAULT_SLICE_LENGTH = timedelta(hours=1)
OFFSET_SPAN = 0.9


@dataclass(frozen=True)
class Slice:
    start: datetime
    end: datetime
    request_from: datetime
    share: int

    @property
    def key(self) -> str:
        return self.start.strftime("%Y%m%dT%H%M%SZ")


def window_start(big_patch_days: Sequence[datetime], since: datetime | None = None) -> datetime:
    if since is not None:
        return _require_aware(since)
    if not big_patch_days:
        raise ValueError("no big patch days to start the window from")
    return max(big_patch_days)


def window_end(now: datetime) -> datetime:
    return _require_aware(now) - BULK_DATA_LAG


def previous_big_day(big_patch_days: Sequence[datetime], before: datetime) -> datetime | None:
    earlier = [day for day in big_patch_days if day < before]
    return max(earlier, default=None)


def plan_slices(
    start: datetime,
    end: datetime,
    target: int,
    seed: int,
    slice_length: timedelta = DEFAULT_SLICE_LENGTH,
) -> list[Slice]:
    count = int((end - start) / slice_length)
    if count < 1:
        raise ValueError(f"window {start} to {end} is shorter than one slice of {slice_length}")
    share = math.ceil(target / count)
    starts = [start + slice_length * index for index in range(count)]
    return [_slice(slice_start, slice_length, share, seed) for slice_start in starts]


def patches_since(notes: Sequence[PatchNote], start: datetime) -> list[PatchNote]:
    return sorted((note for note in notes if note.published_at >= start), key=lambda note: note.published_at)


def _slice(start: datetime, length: timedelta, share: int, seed: int) -> Slice:
    rng = random.Random(f"{seed}:{start.isoformat()}")
    offset_s = rng.randrange(int(length.total_seconds() * OFFSET_SPAN))
    return Slice(start=start, end=start + length, request_from=start + timedelta(seconds=offset_s), share=share)


def _require_aware(moment: datetime) -> datetime:
    if moment.tzinfo is None:
        raise ValueError(f"{moment} has no timezone")
    return moment
