import json
import os
import platform
import shutil
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import joblib
import lightgbm
import numpy
import pandas
import sklearn

from predictlock.features.vector import FEATURE_NAMES
from predictlock.model.evaluate import Scores
from predictlock.model.split import Split
from predictlock.model.train import ModelKind, WinModel

DEFAULT_MODELS_ROOT = Path(__file__).resolve().parents[4] / "models"
MODEL_FILE = "model.joblib"
META_FILE = "meta.json"
CURRENT_FILE = "current.json"


class FeatureMismatchError(Exception):
    pass


class UnknownModelError(Exception):
    pass


@dataclass(frozen=True)
class ModelMeta:
    version: str
    kind: ModelKind
    created_at: str
    feature_names: list[str]
    data_dir: str
    split: dict[str, Any]
    scores: Scores
    details: dict[str, Any] = field(default_factory=dict)
    library_versions: dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "kind": self.kind.value,
            "created_at": self.created_at,
            "feature_names": self.feature_names,
            "data_dir": self.data_dir,
            "split": self.split,
            "scores": self.scores.to_dict(),
            "details": self.details,
            "library_versions": self.library_versions,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ModelMeta":
        return cls(
            version=data["version"],
            kind=ModelKind(data["kind"]),
            created_at=data["created_at"],
            feature_names=list(data["feature_names"]),
            data_dir=data["data_dir"],
            split=data["split"],
            scores=Scores.from_dict(data["scores"]),
            details=data.get("details", {}),
            library_versions=data.get("library_versions", {}),
        )


@dataclass(frozen=True)
class StoredModel:
    meta: ModelMeta
    model: WinModel


@dataclass(frozen=True)
class ModelStore:
    root: Path = DEFAULT_MODELS_ROOT

    def save(
        self, model: WinModel, split: Split, scores: Scores, data_dir: Path, now: datetime | None = None
    ) -> ModelMeta:
        created = (now or datetime.now(UTC)).astimezone(UTC)
        version = self._free_version(f"{model.kind}-{created:%Y%m%dT%H%MZ}")
        meta = ModelMeta(
            version=version,
            kind=model.kind,
            created_at=created.isoformat(timespec="seconds"),
            feature_names=list(FEATURE_NAMES),
            data_dir=str(data_dir),
            split={"boundaries": split.boundaries(), "matches": split.match_counts()},
            scores=scores,
            details=getattr(model, "details", {}),
            library_versions=library_versions(),
        )
        self._write_model_folder(version, model, meta)
        return meta

    def load(self, version: str) -> StoredModel:
        folder = self._existing_folder(version)
        meta = ModelMeta.from_dict(json.loads((folder / META_FILE).read_text(encoding="utf-8")))
        if meta.feature_names != list(FEATURE_NAMES):
            raise FeatureMismatchError(
                f"{version} was trained on {meta.feature_names}, but the code now builds {list(FEATURE_NAMES)}"
            )
        return StoredModel(meta=meta, model=joblib.load(folder / MODEL_FILE))

    def current_version(self) -> str | None:
        path = self.root / CURRENT_FILE
        if not path.exists():
            return None
        return json.loads(path.read_text(encoding="utf-8"))["version"]

    def load_current(self) -> StoredModel | None:
        version = self.current_version()
        return None if version is None else self.load(version)

    def promote(self, version: str) -> None:
        self._existing_folder(version)
        _write_text_atomically(self.root / CURRENT_FILE, json.dumps({"version": version}, indent=2))

    def list_models(self) -> list[ModelMeta]:
        if not self.root.exists():
            return []
        metas = [
            ModelMeta.from_dict(json.loads(path.read_text(encoding="utf-8")))
            for path in self.root.glob(f"*/{META_FILE}")
        ]
        return sorted(metas, key=lambda meta: (meta.created_at, meta.version))

    def _existing_folder(self, version: str) -> Path:
        folder = self.root / version
        if not (folder / META_FILE).exists() or not (folder / MODEL_FILE).exists():
            raise UnknownModelError(f"no saved model {version} in {self.root}")
        return folder

    def _free_version(self, base: str) -> str:
        version, number = base, 1
        while (self.root / version).exists():
            number += 1
            version = f"{base}-{number}"
        return version

    def _write_model_folder(self, version: str, model: WinModel, meta: ModelMeta) -> None:
        temporary = self.root / f".{version}.tmp"
        if temporary.exists():
            shutil.rmtree(temporary)
        temporary.mkdir(parents=True)
        joblib.dump(model, temporary / MODEL_FILE)
        (temporary / META_FILE).write_text(json.dumps(meta.to_dict(), indent=2), encoding="utf-8")
        os.replace(temporary, self.root / version)


def library_versions() -> dict[str, str]:
    return {
        "python": platform.python_version(),
        "scikit-learn": sklearn.__version__,
        "lightgbm": lightgbm.__version__,
        "numpy": numpy.__version__,
        "pandas": pandas.__version__,
    }


def _write_text_atomically(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp")
    temporary.write_text(text, encoding="utf-8")
    os.replace(temporary, path)
