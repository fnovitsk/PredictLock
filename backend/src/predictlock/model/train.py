import warnings
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Protocol

import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.calibration import CalibratedClassifierCV
from sklearn.frozen import FrozenEstimator
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import log_loss
from sklearn.model_selection import GroupKFold
from sklearn.pipeline import Pipeline, make_pipeline
from sklearn.preprocessing import StandardScaler

from predictlock.features.dataset import LABEL, WEIGHT
from predictlock.features.vector import FEATURE_NAMES, NET_WORTH_LEAD_SHARE, features_from_state
from predictlock.model.split import Split

LIGHTGBM_ROUNDS = 2000
LIGHTGBM_LEARNING_RATE = 0.03
EARLY_STOPPING_ROUNDS = 100
LIGHTGBM_GRID: tuple[dict[str, int], ...] = tuple(
    {"num_leaves": leaves, "min_child_samples": samples} for leaves in (15, 31, 63) for samples in (50, 200)
)
CALIBRATION_METHODS = ("isotonic", "sigmoid")
CALIBRATION_FOLDS = 2
RANDOM_STATE = 0
FROZEN_WEIGHTS_WARNING = "Since FrozenEstimator does not appear to accept sample_weight"


class ModelKind(StrEnum):
    CONSTANT = "constant"
    LEAD_SHARE = "lead_share"
    LOGISTIC = "logistic"
    LIGHTGBM = "lightgbm"


class WinModel(Protocol):
    @property
    def kind(self) -> ModelKind: ...

    def predict_p_hidden_king_win(self, features: pd.DataFrame) -> np.ndarray: ...


@dataclass(frozen=True)
class ConstantModel:
    p_hidden_king_win: float = 0.5
    kind: ModelKind = ModelKind.CONSTANT

    def predict_p_hidden_king_win(self, features: pd.DataFrame) -> np.ndarray:
        return np.full(len(features), self.p_hidden_king_win)


@dataclass(frozen=True)
class EstimatorModel:
    kind: ModelKind
    estimator: Any
    feature_names: tuple[str, ...]
    details: dict[str, Any]

    def predict_p_hidden_king_win(self, features: pd.DataFrame) -> np.ndarray:
        return self.estimator.predict_proba(features[list(self.feature_names)])[:, 1]


@dataclass(frozen=True)
class ModelInputs:
    features: pd.DataFrame
    labels: np.ndarray
    weights: np.ndarray
    groups: np.ndarray


def model_inputs(rows: pd.DataFrame) -> ModelInputs:
    return ModelInputs(
        features=features_from_state(rows).reset_index(drop=True),
        labels=rows[LABEL].to_numpy(dtype=bool),
        weights=rows[WEIGHT].to_numpy(dtype=float),
        groups=rows["match_id"].to_numpy(),
    )


def train_model(kind: ModelKind, split: Split) -> WinModel:
    match kind:
        case ModelKind.CONSTANT:
            return ConstantModel()
        case ModelKind.LEAD_SHARE:
            return fit_logistic(split, (NET_WORTH_LEAD_SHARE,), ModelKind.LEAD_SHARE)
        case ModelKind.LOGISTIC:
            return fit_logistic(split)
        case ModelKind.LIGHTGBM:
            return fit_lightgbm(split)


def fit_logistic(
    split: Split, feature_names: tuple[str, ...] = FEATURE_NAMES, kind: ModelKind = ModelKind.LOGISTIC
) -> EstimatorModel:
    train = model_inputs(split.train)
    pipeline = make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000))
    pipeline.fit(train.features[list(feature_names)], train.labels, logisticregression__sample_weight=train.weights)
    return EstimatorModel(kind, pipeline, feature_names, {"coefficients": _coefficients(pipeline, feature_names)})


def fit_lightgbm(split: Split) -> EstimatorModel:
    train = model_inputs(split.train)
    calibration = model_inputs(split.calibration)
    searched = [(_fit_booster(train, calibration, params), params) for params in LIGHTGBM_GRID]
    scored = [
        (weighted_log_loss(calibration, booster.predict_proba(calibration.features)[:, 1]), booster, params)
        for booster, params in searched
    ]
    best_loss, booster, params = min(scored, key=lambda entry: entry[0])
    method = _choose_calibration_method(booster, calibration)
    calibrated = _calibrate(booster, calibration, method)
    details = {
        "params": params,
        "best_iteration": int(booster.best_iteration_),
        "uncalibrated_calibration_log_loss": best_loss,
        "calibration_method": method,
        "search": [{"params": entry[2], "calibration_log_loss": entry[0]} for entry in scored],
    }
    return EstimatorModel(ModelKind.LIGHTGBM, calibrated, FEATURE_NAMES, details)


def weighted_log_loss(inputs: ModelInputs, p_hidden_king_win: np.ndarray) -> float:
    return float(log_loss(inputs.labels, p_hidden_king_win, sample_weight=inputs.weights, labels=[False, True]))


def _fit_booster(train: ModelInputs, calibration: ModelInputs, params: dict[str, int]) -> lgb.LGBMClassifier:
    booster = lgb.LGBMClassifier(
        n_estimators=LIGHTGBM_ROUNDS,
        learning_rate=LIGHTGBM_LEARNING_RATE,
        random_state=RANDOM_STATE,
        verbose=-1,
        **params,
    )
    booster.fit(
        train.features,
        train.labels,
        sample_weight=train.weights,
        eval_X=(calibration.features,),
        eval_y=(calibration.labels,),
        eval_sample_weight=[calibration.weights],
        callbacks=[lgb.early_stopping(EARLY_STOPPING_ROUNDS, verbose=False)],
    )
    return booster


def _choose_calibration_method(booster: lgb.LGBMClassifier, calibration: ModelInputs) -> str:
    losses = {method: _cross_validated_loss(booster, calibration, method) for method in CALIBRATION_METHODS}
    return min(losses, key=losses.__getitem__)


def _cross_validated_loss(booster: lgb.LGBMClassifier, inputs: ModelInputs, method: str) -> float:
    losses = []
    for fit_rows, score_rows in GroupKFold(CALIBRATION_FOLDS).split(inputs.features, groups=inputs.groups):
        calibrated = _calibrate(booster, _subset(inputs, fit_rows), method)
        held_out = _subset(inputs, score_rows)
        losses.append(weighted_log_loss(held_out, calibrated.predict_proba(held_out.features)[:, 1]))
    return float(np.mean(losses))


def _calibrate(booster: lgb.LGBMClassifier, inputs: ModelInputs, method: str) -> CalibratedClassifierCV:
    calibrated = CalibratedClassifierCV(FrozenEstimator(booster), method=method)
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", message=FROZEN_WEIGHTS_WARNING, category=UserWarning)
        calibrated.fit(inputs.features, inputs.labels, sample_weight=inputs.weights)
    return calibrated


def _subset(inputs: ModelInputs, rows: np.ndarray) -> ModelInputs:
    return ModelInputs(
        features=inputs.features.iloc[rows].reset_index(drop=True),
        labels=inputs.labels[rows],
        weights=inputs.weights[rows],
        groups=inputs.groups[rows],
    )


def _coefficients(pipeline: Pipeline, feature_names: tuple[str, ...]) -> dict[str, float]:
    logistic = pipeline[-1]
    return {"intercept": float(logistic.intercept_[0])} | {
        name: float(weight) for name, weight in zip(feature_names, logistic.coef_[0], strict=True)
    }
