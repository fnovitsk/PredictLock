from datetime import UTC, datetime
from pathlib import Path

import pytest

from predictlock.model.evaluate import score_model
from predictlock.model.split import time_split
from predictlock.model.store import ModelStore
from predictlock.model.train import ModelKind, train_model
from synthetic_data import synthetic_dataset

MODEL_CREATED_AT = datetime(2026, 11, 29, 14, 5, tzinfo=UTC)


@pytest.fixture(scope="module")
def models_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    split = time_split(synthetic_dataset(200))
    model = train_model(ModelKind.LOGISTIC, split)
    store = ModelStore(tmp_path_factory.mktemp("models"))
    meta = store.save(model, split, score_model(model, split.test), Path("data"), MODEL_CREATED_AT)
    store.promote(meta.version)
    return store.root
