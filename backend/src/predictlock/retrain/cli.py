import argparse
from collections.abc import Callable, Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path

from predictlock.api_client import DeadlockApiClient
from predictlock.ingest.cli import ClientFactory, run_download
from predictlock.ingest.paths import DEFAULT_DATA_ROOT, DataPaths
from predictlock.model.cli import NoTrainingDataError, train_and_compare
from predictlock.model.store import ModelMeta, ModelStore
from predictlock.model.train import ModelKind

RETRAIN_KINDS = (ModelKind.LOGISTIC, ModelKind.LIGHTGBM)
DEFAULT_RUNS_ROOT = DEFAULT_DATA_ROOT / "runs"

Clock = Callable[[], datetime]
Ingest = Callable[[DataPaths], int]
Confirm = Callable[[str], bool]


def ask(prompt: str) -> bool:
    try:
        return input(prompt).strip().lower() in ("y", "yes")
    except EOFError:
        return False


def main(
    argv: Sequence[str] | None = None,
    client_factory: ClientFactory = DeadlockApiClient,
    now: Clock = lambda: datetime.now(UTC),
    confirm: Confirm = ask,
) -> int:
    args = build_parser().parse_args(argv)
    slice_length = timedelta(hours=args.slice_hours)

    def ingest(paths: DataPaths) -> int:
        return run_download(paths, args.target, args.since, slice_length, client_factory, now)

    store = ModelStore(args.models_dir) if args.models_dir else ModelStore()
    paths = DataPaths(run_folder(args.runs_dir, now()))
    return retrain(paths, store, ingest, now, confirm, args.yes)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m predictlock.retrain")
    parser.add_argument("--target", type=_positive_int, default=10_000, help="matches to download")
    parser.add_argument("--since", type=_utc_date, help="window start, YYYY-MM-DD in UTC")
    parser.add_argument("--slice-hours", type=_positive_float, default=1.0, help="hours per slice")
    parser.add_argument("--runs-dir", type=Path, default=DEFAULT_RUNS_ROOT, help="folder for each run's data")
    parser.add_argument("--models-dir", type=Path, help="models folder (default: the project's models/)")
    parser.add_argument("--yes", action="store_true", help="promote the best new model without asking")
    return parser


def run_folder(runs_root: Path, started: datetime) -> Path:
    return runs_root / f"{started.astimezone(UTC):%Y%m%d}"


def retrain(paths: DataPaths, store: ModelStore, ingest: Ingest, now: Clock, confirm: Confirm, assume_yes: bool) -> int:
    print(f"Run folder: {paths.root}")
    code = ingest(paths)
    if code != 0:
        return code
    try:
        saved = [train_and_compare(paths, store, kind, refresh=False, now=now) for kind in RETRAIN_KINDS]
    except NoTrainingDataError as error:
        print(error)
        return 2
    best = min(saved, key=lambda meta: meta.scores.overall.log_loss)
    if assume_yes or confirm(_promote_prompt(store, best)):
        store.promote(best.version)
        print(f"{best.version} is now the current model.")
    else:
        print(f"Nothing promoted. To promote later: python -m predictlock.model promote {best.version}")
    return 0


def _promote_prompt(store: ModelStore, best: ModelMeta) -> str:
    current = store.current_version()
    against = "no model is current yet" if current is None else f"the current model is {current}"
    return (
        f"Best new model: {best.version}, test log loss {best.scores.overall.log_loss:.4f} ({against}). "
        "Promote it? [y/N] "
    )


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
