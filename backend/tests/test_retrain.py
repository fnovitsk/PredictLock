from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import pytest

from predictlock.features.dataset import dataset_file
from predictlock.ingest.paths import DataPaths
from predictlock.model.store import ModelStore
from predictlock.retrain.cli import ask, build_parser, retrain, run_folder
from synthetic_data import synthetic_dataset

NOW = datetime(2026, 11, 29, 14, 5, tzinfo=UTC)


class FakeIngest:
    def __init__(self, code: int = 0) -> None:
        self.code = code
        self.calls: list[Path] = []

    def __call__(self, paths: DataPaths) -> int:
        self.calls.append(paths.root)
        if self.code == 0:
            path = dataset_file(paths)
            path.parent.mkdir(parents=True, exist_ok=True)
            synthetic_dataset(200).to_parquet(path, index=False)
        return self.code


class Answers:
    def __init__(self, answer: bool) -> None:
        self.answer = answer
        self.prompts: list[str] = []

    def __call__(self, prompt: str) -> bool:
        self.prompts.append(prompt)
        return self.answer


def never_asked(prompt: str) -> bool:
    raise AssertionError(f"asked: {prompt}")


@pytest.fixture
def paths(tmp_path: Path) -> DataPaths:
    return DataPaths(run_folder(tmp_path / "runs", NOW))


@pytest.fixture
def store(tmp_path: Path) -> ModelStore:
    return ModelStore(tmp_path / "models")


def test_declining_saves_both_models_without_promoting(
    paths: DataPaths, store: ModelStore, capsys: pytest.CaptureFixture[str]
) -> None:
    answers = Answers(False)

    code = retrain(paths, store, FakeIngest(), lambda: NOW, answers, assume_yes=False)

    output = capsys.readouterr().out
    assert code == 0
    assert sorted(meta.kind.value for meta in store.list_models()) == ["lightgbm", "logistic"]
    assert store.current_version() is None
    assert len(answers.prompts) == 1
    assert "no model is current yet" in answers.prompts[0]
    assert "Nothing promoted. To promote later: python -m predictlock.model promote" in output


def test_confirming_promotes_the_best_new_model(paths: DataPaths, store: ModelStore) -> None:
    code = retrain(paths, store, FakeIngest(), lambda: NOW, Answers(True), assume_yes=False)

    best = min(store.list_models(), key=lambda meta: meta.scores.overall.log_loss)
    assert code == 0
    assert store.current_version() == best.version


def test_yes_promotes_without_asking(paths: DataPaths, store: ModelStore) -> None:
    assert retrain(paths, store, FakeIngest(), lambda: NOW, never_asked, assume_yes=True) == 0
    assert store.current_version() is not None


def test_the_prompt_names_the_current_model(paths: DataPaths, store: ModelStore) -> None:
    retrain(paths, store, FakeIngest(), lambda: NOW, never_asked, assume_yes=True)
    current = store.current_version()
    answers = Answers(False)

    retrain(paths, store, FakeIngest(), lambda: NOW + timedelta(minutes=1), answers, assume_yes=False)

    assert f"the current model is {current}" in answers.prompts[0]
    assert store.current_version() == current


def test_a_failed_ingest_stops_before_training(paths: DataPaths, store: ModelStore) -> None:
    ingest = FakeIngest(code=2)

    assert retrain(paths, store, ingest, lambda: NOW, never_asked, assume_yes=True) == 2
    assert ingest.calls == [paths.root]
    assert store.list_models() == []


def test_an_ingest_without_eligible_matches_stops(
    paths: DataPaths, store: ModelStore, capsys: pytest.CaptureFixture[str]
) -> None:
    def empty_ingest(paths: DataPaths) -> int:
        return 0

    assert retrain(paths, store, empty_ingest, lambda: NOW, never_asked, assume_yes=True) == 2
    assert "Run python -m predictlock.ingest first" in capsys.readouterr().out


def test_each_day_gets_its_own_run_folder(tmp_path: Path) -> None:
    late_evening_east = datetime(2026, 11, 30, 1, 0, tzinfo=timezone(timedelta(hours=5)))

    assert run_folder(tmp_path, NOW) == tmp_path / "20261129"
    assert run_folder(tmp_path, late_evening_east) == tmp_path / "20261129"


def test_parser_defaults() -> None:
    args = build_parser().parse_args([])

    assert (args.target, args.since, args.slice_hours, args.yes) == (10_000, None, 1.0, False)
    assert args.runs_dir.name == "runs"


@pytest.mark.parametrize(("typed", "expected"), [("y", True), ("YES", True), ("", False), ("n", False)])
def test_ask_accepts_only_yes(typed: str, expected: bool, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("builtins.input", lambda prompt: typed)

    assert ask("Promote? ") is expected


def test_ask_treats_no_input_as_no(monkeypatch: pytest.MonkeyPatch) -> None:
    def closed_input(prompt: str) -> str:
        raise EOFError

    monkeypatch.setattr("builtins.input", closed_input)

    assert ask("Promote? ") is False
