import argparse
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from predictlock.features.dataset import dataset_file, load_dataset
from predictlock.ingest.paths import DataPaths
from predictlock.model.evaluate import Metrics, score_model
from predictlock.model.split import Split, time_split
from predictlock.model.store import FeatureMismatchError, ModelMeta, ModelStore, UnknownModelError
from predictlock.model.train import ModelKind, train_model

TRAINABLE_KINDS = (ModelKind.LOGISTIC, ModelKind.LIGHTGBM)
BASELINES = {ModelKind.CONSTANT: "always 50%", ModelKind.LEAD_SHARE: "lead share only"}

Clock = Callable[[], datetime]


class NoTrainingDataError(Exception):
    pass


@dataclass(frozen=True)
class ScoreRow:
    name: str
    metrics: Metrics


def main(argv: Sequence[str] | None = None, now: Clock = lambda: datetime.now(UTC)) -> int:
    args = build_parser().parse_args(argv)
    paths = DataPaths(args.data_dir) if args.data_dir else DataPaths()
    store = ModelStore(args.models_dir) if args.models_dir else ModelStore()
    if args.command == "features":
        return run_features(paths, args.refresh)
    if args.command == "train":
        return run_train(paths, store, ModelKind(args.kind), args.refresh, now)
    if args.command == "list":
        return run_list(store)
    return run_promote(store, args.version)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m predictlock.model")
    parser.add_argument("--data-dir", type=Path, help="data folder (default: the project's data/)")
    parser.add_argument("--models-dir", type=Path, help="models folder (default: the project's models/)")
    commands = parser.add_subparsers(dest="command", required=True)
    features = commands.add_parser("features", help="build or refresh the training dataset cache")
    features.add_argument("--refresh", action="store_true", help="rebuild even if the cache looks current")
    train = commands.add_parser("train", help="train, evaluate and save a model, without promoting it")
    train.add_argument("--kind", required=True, choices=[kind.value for kind in TRAINABLE_KINDS])
    train.add_argument("--refresh", action="store_true", help="rebuild the dataset cache first")
    commands.add_parser("list", help="list saved models, marking the current one")
    promote = commands.add_parser("promote", help="make a saved model the current one")
    promote.add_argument("version")
    return parser


def run_features(paths: DataPaths, refresh: bool) -> int:
    dataset = load_dataset(paths, refresh)
    print(f"Dataset: {dataset['match_id'].nunique():,} matches, {len(dataset):,} rows in {dataset_file(paths)}")
    return 0


def run_train(paths: DataPaths, store: ModelStore, kind: ModelKind, refresh: bool, now: Clock) -> int:
    try:
        meta = train_and_compare(paths, store, kind, refresh, now)
    except NoTrainingDataError as error:
        print(error, file=sys.stderr)
        return 2
    print(f"Saved {meta.version}. It is not the current model until you run: promote {meta.version}")
    return 0


def train_and_compare(paths: DataPaths, store: ModelStore, kind: ModelKind, refresh: bool, now: Clock) -> ModelMeta:
    split = time_split(_training_dataset(paths, refresh))
    model = train_model(kind, split)
    scores = score_model(model, split.test)
    meta = store.save(model, split, scores, paths.root, now())
    rows = [*baseline_rows(split), *current_rows(store, split), ScoreRow(f"new {meta.version}", scores.overall)]
    print_comparison(split, rows)
    return meta


def baseline_rows(split: Split) -> list[ScoreRow]:
    return [
        ScoreRow(name, score_model(train_model(kind, split), split.test).overall) for kind, name in BASELINES.items()
    ]


def current_rows(store: ModelStore, split: Split) -> list[ScoreRow]:
    version = store.current_version()
    if version is None:
        return []
    try:
        current = store.load(version)
    except (FeatureMismatchError, UnknownModelError) as error:
        print(f"Current model {version} can't be scored: {error}")
        return []
    return [ScoreRow(f"current {version}", score_model(current.model, split.test).overall)]


def print_comparison(split: Split, rows: Sequence[ScoreRow]) -> None:
    test = split.test
    print(
        f"Test set: {test['match_id'].nunique():,} matches, {len(test):,} rows, "
        f"{test['start_time'].min():%Y-%m-%d} to {test['start_time'].max():%Y-%m-%d}"
    )
    width = max(len(row.name) for row in rows)
    print(f"  {'model':<{width}}  log loss  brier   accuracy  calib. error")
    for row in rows:
        metrics = row.metrics
        print(
            f"  {row.name:<{width}}  {metrics.log_loss:8.4f}  {metrics.brier:6.4f}  "
            f"{metrics.accuracy:8.1%}  {metrics.expected_calibration_error:12.4f}"
        )


def run_list(store: ModelStore) -> int:
    metas = store.list_models()
    if not metas:
        print(f"No saved models in {store.root}.")
        return 0
    current = store.current_version()
    width = max(len(meta.version) for meta in metas)
    print(f"    {'version':<{width}}  created (UTC)        test log loss  test matches")
    for meta in metas:
        marker = "*" if meta.version == current else " "
        print(
            f"  {marker} {meta.version:<{width}}  {meta.created_at[:16].replace('T', ' '):<19}  "
            f"{meta.scores.overall.log_loss:13.4f}  {meta.scores.overall.matches:12,}"
        )
    if current is None:
        print("No model is current yet.")
    return 0


def run_promote(store: ModelStore, version: str) -> int:
    try:
        store.load(version)
        store.promote(version)
    except (FeatureMismatchError, UnknownModelError) as error:
        print(error, file=sys.stderr)
        return 2
    print(f"{version} is now the current model.")
    return 0


def _training_dataset(paths: DataPaths, refresh: bool) -> pd.DataFrame:
    dataset = load_dataset(paths, refresh)
    if dataset.empty:
        raise NoTrainingDataError(f"No eligible matches in {paths.root}. Run python -m predictlock.ingest first.")
    return dataset
