import numpy as np
import pytest

from predictlock.features.state import StateField, state_column
from predictlock.features.vector import FEATURE_NAMES, NET_WORTH_LEAD_SHARE
from predictlock.model.split import Split, time_split
from predictlock.model.train import (
    LIGHTGBM_GRID,
    EstimatorModel,
    ModelKind,
    WinModel,
    model_inputs,
    train_model,
    weighted_log_loss,
)
from predictlock.teams import Team
from synthetic_data import synthetic_dataset


@pytest.fixture(scope="module")
def split() -> Split:
    return time_split(synthetic_dataset())


@pytest.fixture(scope="module")
def models(split: Split) -> dict[ModelKind, WinModel]:
    return {kind: train_model(kind, split) for kind in ModelKind}


def held_out_loss(split: Split, model: WinModel) -> float:
    test = model_inputs(split.test)
    return weighted_log_loss(test, model.predict_p_hidden_king_win(test.features))


def test_constant_model_predicts_even_odds(split: Split, models: dict[ModelKind, WinModel]) -> None:
    features = model_inputs(split.test).features

    assert np.all(models[ModelKind.CONSTANT].predict_p_hidden_king_win(features) == 0.5)


@pytest.mark.parametrize("kind", [ModelKind.LEAD_SHARE, ModelKind.LOGISTIC, ModelKind.LIGHTGBM])
def test_trained_models_beat_even_odds(kind: ModelKind, split: Split, models: dict[ModelKind, WinModel]) -> None:
    assert held_out_loss(split, models[kind]) < held_out_loss(split, models[ModelKind.CONSTANT])


@pytest.mark.parametrize("kind", list(ModelKind))
def test_every_model_reports_its_kind_and_valid_probabilities(
    kind: ModelKind, split: Split, models: dict[ModelKind, WinModel]
) -> None:
    p = models[kind].predict_p_hidden_king_win(model_inputs(split.test).features)

    assert models[kind].kind is kind
    assert p.shape == (len(split.test),)
    assert np.all((p >= 0) & (p <= 1))


def test_lead_share_baseline_uses_only_the_lead_share(models: dict[ModelKind, WinModel]) -> None:
    model = models[ModelKind.LEAD_SHARE]

    assert isinstance(model, EstimatorModel)
    assert model.feature_names == (NET_WORTH_LEAD_SHARE,)


def test_a_bigger_hidden_king_lead_raises_p_hidden_king_win(split: Split, models: dict[ModelKind, WinModel]) -> None:
    rows = split.test.iloc[[0]].copy()
    rows[state_column(Team.HIDDEN_KING, StateField.NET_WORTH)] = 30_000
    rows[state_column(Team.ARCHMOTHER, StateField.NET_WORTH)] = 20_000
    ahead = model_inputs(rows).features
    behind = model_inputs(
        rows.assign(
            **{
                state_column(Team.HIDDEN_KING, StateField.NET_WORTH): 20_000,
                state_column(Team.ARCHMOTHER, StateField.NET_WORTH): 30_000,
            }
        )
    ).features

    for kind in (ModelKind.LEAD_SHARE, ModelKind.LOGISTIC):
        model = models[kind]
        assert model.predict_p_hidden_king_win(ahead)[0] > 0.5 > model.predict_p_hidden_king_win(behind)[0]


def test_predictions_do_not_depend_on_column_order(split: Split, models: dict[ModelKind, WinModel]) -> None:
    features = model_inputs(split.test).features
    reordered = features[list(reversed(FEATURE_NAMES))]

    for model in models.values():
        np.testing.assert_allclose(
            model.predict_p_hidden_king_win(features), model.predict_p_hidden_king_win(reordered)
        )


def test_logistic_records_its_coefficients(models: dict[ModelKind, WinModel]) -> None:
    model = models[ModelKind.LOGISTIC]

    assert isinstance(model, EstimatorModel)
    assert set(model.details["coefficients"]) == {"intercept", *FEATURE_NAMES}


def test_lightgbm_records_its_search_and_calibration(models: dict[ModelKind, WinModel]) -> None:
    model = models[ModelKind.LIGHTGBM]

    assert isinstance(model, EstimatorModel)
    assert model.details["params"] in LIGHTGBM_GRID
    assert model.details["calibration_method"] in ("isotonic", "sigmoid")
    assert len(model.details["search"]) == len(LIGHTGBM_GRID)
    assert model.details["best_iteration"] >= 1
