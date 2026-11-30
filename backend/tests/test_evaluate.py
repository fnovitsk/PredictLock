import json
import math

import numpy as np
import pytest

from predictlock.model.evaluate import (
    CALIBRATION_BINS,
    Predictions,
    Scores,
    calibration_bins,
    metrics,
    score,
    score_model,
)
from predictlock.model.split import time_split
from predictlock.model.train import ModelKind, train_model
from synthetic_data import synthetic_dataset


def predictions(
    labels: list[bool],
    p: list[float],
    weights: list[float] | None = None,
    game_time_s: list[int] | None = None,
    match_ids: list[int] | None = None,
) -> Predictions:
    count = len(labels)
    return Predictions(
        labels=np.array(labels),
        p_hidden_king_win=np.array(p),
        weights=np.array(weights if weights is not None else [1 / count] * count),
        game_time_s=np.array(game_time_s if game_time_s is not None else [300] * count),
        match_ids=np.array(match_ids if match_ids is not None else list(range(count))),
    )


HAND = predictions([True, False, True, False], [0.8, 0.2, 0.6, 0.6], match_ids=[1, 1, 2, 2])


def test_metrics_match_hand_computed_values() -> None:
    result = metrics(HAND)

    assert result.log_loss == pytest.approx(-(math.log(0.8) * 2 + math.log(0.6) + math.log(0.4)) / 4)
    assert result.brier == pytest.approx(0.15)
    assert result.accuracy == pytest.approx(0.75)
    assert result.matches == 2
    assert result.rows == 4


def test_expected_calibration_error_matches_hand_value() -> None:
    assert metrics(HAND).expected_calibration_error == pytest.approx(0.25 * 0.2 + 0.5 * 0.1 + 0.25 * 0.2)


def test_weights_change_the_metrics() -> None:
    light_miss = predictions([True, False], [0.9, 0.9], weights=[0.75, 0.25])
    heavy_miss = predictions([True, False], [0.9, 0.9], weights=[0.25, 0.75])

    assert metrics(light_miss).accuracy == pytest.approx(0.75)
    assert metrics(heavy_miss).accuracy == pytest.approx(0.25)
    assert metrics(light_miss).log_loss < metrics(heavy_miss).log_loss


def test_calibration_bins_skip_empty_bins_and_hold_the_top_edge() -> None:
    bins = calibration_bins(predictions([True, False, True], [0.05, 0.55, 1.0]))

    assert [(entry.lower, entry.upper) for entry in bins] == [(0.0, 0.1), (0.5, 0.6), (0.9, 1.0)]
    assert bins[-1].mean_predicted == 1.0
    assert sum(entry.weight_share for entry in bins) == pytest.approx(1.0)
    assert len(bins) <= CALIBRATION_BINS


def test_time_buckets_split_at_their_start() -> None:
    scores = score(predictions([True, False, True, False], [0.6, 0.4, 0.7, 0.3], game_time_s=[599, 600, 1800, 2400]))

    assert {name: entry.rows for name, entry in scores.by_time.items()} == {"0-10": 1, "10-20": 1, "30+": 2}


def test_scores_round_trip_through_json() -> None:
    scores = score(HAND)

    assert Scores.from_dict(json.loads(json.dumps(scores.to_dict()))) == scores


def test_score_model_scores_the_rows_it_is_given() -> None:
    split = time_split(synthetic_dataset())
    model = train_model(ModelKind.LOGISTIC, split)

    scores = score_model(model, split.test)

    assert scores.overall.rows == len(split.test)
    assert scores.overall.matches == split.test["match_id"].nunique()
    assert scores.overall.log_loss < score_model(train_model(ModelKind.CONSTANT, split), split.test).overall.log_loss
