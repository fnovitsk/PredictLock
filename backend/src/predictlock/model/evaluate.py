from dataclasses import asdict, dataclass
from typing import Any

import numpy as np
import pandas as pd
from sklearn.metrics import brier_score_loss, log_loss

from predictlock.features.vector import GAME_TIME
from predictlock.model.train import WinModel, model_inputs

CALIBRATION_BINS = 10


@dataclass(frozen=True)
class TimeBucket:
    name: str
    start_s: int
    end_s: int | None

    def contains(self, game_time_s: np.ndarray) -> np.ndarray:
        after_start = game_time_s >= self.start_s
        return after_start if self.end_s is None else after_start & (game_time_s < self.end_s)


TIME_BUCKETS = (
    TimeBucket("0-10", 0, 600),
    TimeBucket("10-20", 600, 1200),
    TimeBucket("20-30", 1200, 1800),
    TimeBucket("30+", 1800, None),
)


@dataclass(frozen=True)
class Metrics:
    log_loss: float
    brier: float
    accuracy: float
    expected_calibration_error: float
    matches: int
    rows: int


@dataclass(frozen=True)
class CalibrationBin:
    lower: float
    upper: float
    mean_predicted: float
    observed_rate: float
    weight_share: float
    rows: int


@dataclass(frozen=True)
class Scores:
    overall: Metrics
    by_time: dict[str, Metrics]
    calibration: list[CalibrationBin]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Scores":
        return cls(
            overall=Metrics(**data["overall"]),
            by_time={name: Metrics(**metrics) for name, metrics in data["by_time"].items()},
            calibration=[CalibrationBin(**entry) for entry in data["calibration"]],
        )


@dataclass(frozen=True)
class Predictions:
    labels: np.ndarray
    p_hidden_king_win: np.ndarray
    weights: np.ndarray
    game_time_s: np.ndarray
    match_ids: np.ndarray

    def where(self, mask: np.ndarray) -> "Predictions":
        return Predictions(
            self.labels[mask],
            self.p_hidden_king_win[mask],
            self.weights[mask],
            self.game_time_s[mask],
            self.match_ids[mask],
        )


def score_model(model: WinModel, rows: pd.DataFrame) -> Scores:
    inputs = model_inputs(rows)
    return score(
        Predictions(
            labels=inputs.labels,
            p_hidden_king_win=model.predict_p_hidden_king_win(inputs.features),
            weights=inputs.weights,
            game_time_s=inputs.features[GAME_TIME].to_numpy(),
            match_ids=inputs.groups,
        )
    )


def score(predictions: Predictions) -> Scores:
    by_time = {
        bucket.name: metrics(predictions.where(mask))
        for bucket in TIME_BUCKETS
        if (mask := bucket.contains(predictions.game_time_s)).any()
    }
    return Scores(overall=metrics(predictions), by_time=by_time, calibration=calibration_bins(predictions))


def metrics(predictions: Predictions) -> Metrics:
    labels, p, weights = predictions.labels, predictions.p_hidden_king_win, predictions.weights
    return Metrics(
        log_loss=float(log_loss(labels, p, sample_weight=weights, labels=[False, True])),
        brier=float(brier_score_loss(labels, p, sample_weight=weights, pos_label=True)),
        accuracy=float(np.average((p > 0.5) == labels, weights=weights)),
        expected_calibration_error=expected_calibration_error(calibration_bins(predictions)),
        matches=int(len(np.unique(predictions.match_ids))),
        rows=int(len(labels)),
    )


def calibration_bins(predictions: Predictions) -> list[CalibrationBin]:
    p, weights = predictions.p_hidden_king_win, predictions.weights
    index = np.minimum((p * CALIBRATION_BINS).astype(int), CALIBRATION_BINS - 1)
    total = weights.sum()
    bins = []
    for number in range(CALIBRATION_BINS):
        mask = index == number
        if not mask.any():
            continue
        bins.append(
            CalibrationBin(
                lower=number / CALIBRATION_BINS,
                upper=(number + 1) / CALIBRATION_BINS,
                mean_predicted=float(np.average(p[mask], weights=weights[mask])),
                observed_rate=float(np.average(predictions.labels[mask], weights=weights[mask])),
                weight_share=float(weights[mask].sum() / total),
                rows=int(mask.sum()),
            )
        )
    return bins


def expected_calibration_error(bins: list[CalibrationBin]) -> float:
    return float(sum(entry.weight_share * abs(entry.mean_predicted - entry.observed_rate) for entry in bins))
