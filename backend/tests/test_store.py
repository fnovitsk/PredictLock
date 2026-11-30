import json
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pytest

from predictlock.features.vector import FEATURE_NAMES
from predictlock.model.evaluate import score_model
from predictlock.model.split import Split, time_split
from predictlock.model.store import (
    CURRENT_FILE,
    META_FILE,
    FeatureMismatchError,
    ModelStore,
    UnknownModelError,
)
from predictlock.model.train import ModelKind, WinModel, model_inputs, train_model
from synthetic_data import synthetic_dataset

NOW = datetime(2026, 11, 29, 14, 5, 30, tzinfo=UTC)
DATA_DIR = Path("data")


@pytest.fixture(scope="module")
def split() -> Split:
    return time_split(synthetic_dataset(200))


@pytest.fixture(scope="module")
def logistic(split: Split) -> WinModel:
    return train_model(ModelKind.LOGISTIC, split)


@pytest.fixture
def store(tmp_path: Path) -> ModelStore:
    return ModelStore(tmp_path / "models")


def save(store: ModelStore, model: WinModel, split: Split, now: datetime = NOW) -> str:
    return store.save(model, split, score_model(model, split.test), DATA_DIR, now).version


def test_save_names_the_version_by_kind_and_time(store: ModelStore, logistic: WinModel, split: Split) -> None:
    assert save(store, logistic, split) == "logistic-20261129T1405Z"


def test_saving_twice_in_one_minute_keeps_both(store: ModelStore, logistic: WinModel, split: Split) -> None:
    first = save(store, logistic, split)
    second = save(store, logistic, split)

    assert (first, second) == ("logistic-20261129T1405Z", "logistic-20261129T1405Z-2")
    assert [meta.version for meta in store.list_models()] == [first, second]


def test_load_round_trips_the_model_and_its_metadata(store: ModelStore, logistic: WinModel, split: Split) -> None:
    scores = score_model(logistic, split.test)
    saved = store.save(logistic, split, scores, DATA_DIR, NOW)

    loaded = store.load(saved.version)
    features = model_inputs(split.test).features

    assert loaded.meta == saved
    assert loaded.meta.scores == scores
    assert loaded.meta.feature_names == list(FEATURE_NAMES)
    assert loaded.meta.split["matches"] == split.match_counts()
    assert loaded.meta.split["boundaries"] == split.boundaries()
    assert set(loaded.meta.library_versions) >= {"python", "scikit-learn", "lightgbm"}
    assert "coefficients" in loaded.meta.details
    np.testing.assert_allclose(
        loaded.model.predict_p_hidden_king_win(features), logistic.predict_p_hidden_king_win(features)
    )


def test_load_refuses_a_model_trained_on_other_features(store: ModelStore, logistic: WinModel, split: Split) -> None:
    version = save(store, logistic, split)
    meta_path = store.root / version / META_FILE
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    meta["feature_names"] = meta["feature_names"][:-1]
    meta_path.write_text(json.dumps(meta), encoding="utf-8")

    with pytest.raises(FeatureMismatchError):
        store.load(version)


def test_no_current_model_until_one_is_promoted(store: ModelStore, logistic: WinModel, split: Split) -> None:
    version = save(store, logistic, split)

    assert store.current_version() is None
    assert store.load_current() is None

    store.promote(version)

    assert store.current_version() == version
    current = store.load_current()
    assert current is not None and current.meta.version == version


def test_promote_switches_the_current_model(store: ModelStore, logistic: WinModel, split: Split) -> None:
    first = save(store, logistic, split)
    second = save(store, train_model(ModelKind.CONSTANT, split), split)
    store.promote(first)

    store.promote(second)

    assert json.loads((store.root / CURRENT_FILE).read_text(encoding="utf-8")) == {"version": second}


def test_unknown_versions_are_refused(store: ModelStore) -> None:
    with pytest.raises(UnknownModelError):
        store.promote("logistic-20990101T0000Z")
    with pytest.raises(UnknownModelError):
        store.load("logistic-20990101T0000Z")


def test_list_models_is_empty_without_a_folder(store: ModelStore) -> None:
    assert store.list_models() == []


def test_constant_model_saves_with_empty_details(store: ModelStore, split: Split) -> None:
    version = save(store, train_model(ModelKind.CONSTANT, split), split)

    assert store.load(version).meta.details == {}
