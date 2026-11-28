import argparse
import sys
from collections.abc import Callable, Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Protocol, Self

from predictlock.api_client import DeadlockApiClient, MatchBatch, MatchQuery, PatchNote
from predictlock.api_client.budget import BYTES_PER_MB, METADATA_COST_MULTIPLIER
from predictlock.ingest.download import Progress, download
from predictlock.ingest.paths import DataPaths
from predictlock.ingest.state import IngestState, PlanMismatchError, load_state, prepare_state
from predictlock.ingest.tables import (
    convert_missing,
    raw_slice_keys,
    reparse,
    table_row_counts,
    unconverted_slice_keys,
)
from predictlock.ingest.window import patches_since

PROGRESS_EVERY = 25


class IngestClient(Protocol):
    def __enter__(self) -> Self: ...

    def __exit__(self, *exc_info: object) -> None: ...

    def big_patch_days(self) -> list[datetime]: ...

    def recent_patches(self) -> list[PatchNote]: ...

    def fetch_matches(self, query: MatchQuery) -> MatchBatch: ...

    def budget_spent_mb(self) -> float: ...


ClientFactory = Callable[[], IngestClient]


def main(
    argv: Sequence[str] | None = None,
    client_factory: ClientFactory = DeadlockApiClient,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> int:
    args = build_parser().parse_args(argv)
    paths = DataPaths(args.data_dir) if args.data_dir else DataPaths()
    if args.command == "download":
        return run_download(paths, args.target, args.since, timedelta(hours=args.slice_hours), client_factory, now)
    if args.command == "reparse":
        return run_reparse(paths)
    return run_status(paths)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m predictlock.ingest")
    parser.add_argument("--data-dir", type=Path, help="data folder (default: the project's data/)")
    commands = parser.add_subparsers(dest="command", required=True)
    download_command = commands.add_parser("download", help="download matches and convert them to parquet")
    download_command.add_argument("--target", type=_positive_int, default=10_000, help="matches to store")
    download_command.add_argument("--since", type=_utc_date, help="window start, YYYY-MM-DD in UTC")
    download_command.add_argument("--slice-hours", type=_positive_float, default=1.0, help="hours per slice")
    commands.add_parser("reparse", help="rebuild every parquet table from the raw files")
    commands.add_parser("status", help="show the saved plan and the stored tables")
    return parser


def run_download(
    paths: DataPaths,
    target: int,
    since: datetime | None,
    slice_length: timedelta,
    client_factory: ClientFactory,
    now: Callable[[], datetime],
) -> int:
    with client_factory() as client:
        big_patch_days = client.big_patch_days()
        try:
            state = prepare_state(paths.state_file, big_patch_days, now(), target, slice_length, since)
        except PlanMismatchError as error:
            print(error, file=sys.stderr)
            return 2
        _print_plan(state)
        _print_patches(patches_since(client.recent_patches(), state.window_start))
        state = download(client, paths, state, big_patch_days, _print_progress, now)
    converted = convert_missing(paths)
    print(f"Stored {state.stored_count():,} matches. Converted {len(converted):,} slices to parquet.")
    return 0


def run_reparse(paths: DataPaths) -> int:
    converted = reparse(paths)
    print(f"Rebuilt parquet tables from {len(converted):,} raw slices.")
    _print_row_counts(paths)
    return 0


def run_status(paths: DataPaths) -> int:
    state = load_state(paths.state_file)
    if state is None:
        print(f"No download has been planned in {paths.root}.")
        return 0
    _print_plan(state)
    read_mb = sum(result.read_compressed_bytes for result in state.done.values()) / BYTES_PER_MB
    print(f"Slices done: {len(state.done):,} of {len(state.slices):,}")
    print(f"Matches stored: {state.stored_count():,} of {state.target:,}")
    print(f"Budget used in total: {read_mb * METADATA_COST_MULTIPLIER:,.0f} MB")
    print(f"Raw slice files: {len(raw_slice_keys(paths)):,}, not yet converted: {len(unconverted_slice_keys(paths)):,}")
    _print_row_counts(paths)
    return 0


def _print_plan(state: IngestState) -> None:
    share = state.slices[0].share if state.slices else 0
    print(f"Window: {state.window_start:%Y-%m-%d %H:%M} to {state.window_end:%Y-%m-%d %H:%M} UTC")
    print(
        f"Plan: {len(state.slices):,} slices of {state.slice_length}, "
        f"up to {share} matches each, target {state.target:,}"
    )


def _print_patches(notes: Sequence[PatchNote]) -> None:
    if not notes:
        return
    print("Patch notes since the window start (check none is a balance patch missing from big-days):")
    for note in notes:
        print(f"  {note.published_at:%Y-%m-%d}  {note.title}")


def _print_progress(progress: Progress) -> None:
    if progress.slices_done % PROGRESS_EVERY and progress.slices_done != progress.slices_total:
        return
    print(
        f"[{progress.slices_done:>{len(str(progress.slices_total))}}/{progress.slices_total}] "
        f"{progress.slice_key}: {progress.stored_matches:,} matches stored, "
        f"{progress.budget_spent_mb:,.0f} MB budget used in the last hour",
        flush=True,
    )


def _print_row_counts(paths: DataPaths) -> None:
    for name, rows in table_row_counts(paths).items():
        print(f"  {name}: {rows:,} rows")


def _utc_date(text: str) -> datetime:
    try:
        return datetime.strptime(text, "%Y-%m-%d").replace(tzinfo=UTC)
    except ValueError as error:
        raise argparse.ArgumentTypeError(f"expected YYYY-MM-DD, got {text!r}") from error


def _positive_int(text: str) -> int:
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return value


def _positive_float(text: str) -> float:
    value = float(text)
    if value <= 0:
        raise argparse.ArgumentTypeError("must be greater than 0")
    return value
