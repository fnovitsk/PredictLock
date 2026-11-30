import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from predictlock.features.dataset import dataset_file
from predictlock.ingest.paths import DataPaths
from predictlock.model.cli import main
from predictlock.model.store import META_FILE, ModelStore
from synthetic_data import synthetic_dataset

NOW = datetime(2026, 11, 29, 14, 5, tzinfo=UTC)


@pytest.fixture
def data_dir(tmp_path: Path) -> Path:
    root = tmp_path / "data"
    path = dataset_file(DataPaths(root))
    path.parent.mkdir(parents=True)
    synthetic_dataset(200).to_parquet(path, index=False)
    return root


@pytest.fixture
def models_dir(tmp_path: Path) -> Path:
    return tmp_path / "models"


def run(data_dir: Path, models_dir: Path, *args: str, now: datetime = NOW) -> int:
    return main(["--data-dir", str(data_dir), "--models-dir", str(models_dir), *args], lambda: now)


def test_features_reports_the_dataset(data_dir: Path, models_dir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(data_dir, models_dir, "features") == 0
    assert "200 matches, 1,200 rows" in capsys.readouterr().out


def test_train_saves_without_promoting(data_dir: Path, models_dir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code = run(data_dir, models_dir, "train", "--kind", "logistic")

    output = capsys.readouterr().out
    assert code == 0
    assert "Test set: 30 matches, 180 rows" in output
    assert "always 50%" in output
    assert "lead share only" in output
    assert "new logistic-20261129T1405Z" in output
    assert "current" not in output.split("Saved")[0]
    assert ModelStore(models_dir).current_version() is None
    assert [meta.version for meta in ModelStore(models_dir).list_models()] == ["logistic-20261129T1405Z"]


def test_train_compares_against_the_current_model(
    data_dir: Path, models_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run(data_dir, models_dir, "train", "--kind", "logistic")
    run(data_dir, models_dir, "promote", "logistic-20261129T1405Z")
    capsys.readouterr()

    assert run(data_dir, models_dir, "train", "--kind", "lightgbm", now=NOW + timedelta(minutes=1)) == 0

    output = capsys.readouterr().out
    assert "current logistic-20261129T1405Z" in output
    assert "new lightgbm-20261129T1406Z" in output
    assert ModelStore(models_dir).current_version() == "logistic-20261129T1405Z"


def test_list_marks_the_current_model(data_dir: Path, models_dir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run(data_dir, models_dir, "train", "--kind", "logistic")
    run(data_dir, models_dir, "train", "--kind", "lightgbm")
    run(data_dir, models_dir, "promote", "lightgbm-20261129T1405Z")
    capsys.readouterr()

    assert run(data_dir, models_dir, "list") == 0

    lines = capsys.readouterr().out.splitlines()
    assert any(line.startswith("  * lightgbm-20261129T1405Z") for line in lines)
    assert any(line.startswith("    logistic-20261129T1405Z") for line in lines)


def test_list_without_models(data_dir: Path, models_dir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(data_dir, models_dir, "list") == 0
    assert "No saved models" in capsys.readouterr().out


def test_list_says_when_no_model_is_current(
    data_dir: Path, models_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run(data_dir, models_dir, "train", "--kind", "logistic")
    capsys.readouterr()

    run(data_dir, models_dir, "list")

    assert "No model is current yet." in capsys.readouterr().out


def test_promote_refuses_an_unknown_version(
    data_dir: Path, models_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(data_dir, models_dir, "promote", "logistic-20990101T0000Z") == 2
    assert "no saved model" in capsys.readouterr().err


def test_promote_refuses_a_model_with_other_features(
    data_dir: Path, models_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run(data_dir, models_dir, "train", "--kind", "logistic")
    meta_path = models_dir / "logistic-20261129T1405Z" / META_FILE
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    meta["feature_names"] = ["game_time_s"]
    meta_path.write_text(json.dumps(meta), encoding="utf-8")

    assert run(data_dir, models_dir, "promote", "logistic-20261129T1405Z") == 2
    assert ModelStore(models_dir).current_version() is None


def test_train_without_data_explains_what_to_do(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(tmp_path / "empty", tmp_path / "models", "train", "--kind", "logistic") == 2
    assert "Run python -m predictlock.ingest first" in capsys.readouterr().err


def test_train_offers_only_real_models() -> None:
    with pytest.raises(SystemExit):
        main(["train", "--kind", "constant"])
