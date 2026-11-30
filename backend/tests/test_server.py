import json
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from predictlock.api_client import ApiRequestError
from predictlock.model.evaluate import score_model
from predictlock.model.split import time_split
from predictlock.model.store import ModelStore
from predictlock.model.train import ModelKind, train_model
from predictlock.replay.source import MatchNotAvailableError, NotStandardMatchError, ReplayMatch, replay_match
from predictlock.server.app import create_app
from predictlock.server.cli import build_parser
from synthetic_data import synthetic_dataset

FIXTURE = Path(__file__).parent / "fixtures" / "bulk_matches.json"
MATCHES = {match["match_id"]: match for match in json.loads(FIXTURE.read_text(encoding="utf-8"))}
MATCH_ID = 143783796
NOW = datetime(2026, 11, 29, 14, 5, tzinfo=UTC)


class FakeSource:
    def __init__(self, error: Exception | None = None) -> None:
        self.error = error
        self.loaded: list[int] = []

    def load(self, match_id: int) -> ReplayMatch:
        self.loaded.append(match_id)
        if self.error is not None:
            raise self.error
        return replay_match(MATCHES[match_id])


@pytest.fixture(scope="module")
def models_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    split = time_split(synthetic_dataset(200))
    model = train_model(ModelKind.LOGISTIC, split)
    store = ModelStore(tmp_path_factory.mktemp("models"))
    meta = store.save(model, split, score_model(model, split.test), Path("data"), NOW)
    store.promote(meta.version)
    return store.root


def client_for(models_dir: Path, source: FakeSource | None = None) -> TestClient:
    return TestClient(create_app(ModelStore(models_dir), source or FakeSource()))


def test_timeline_returns_the_match_curve_and_markers(models_dir: Path) -> None:
    response = client_for(models_dir).get(f"/api/matches/{MATCH_ID}/timeline")

    body = response.json()
    assert response.status_code == 200
    assert body["match_id"] == MATCH_ID
    assert body["duration_s"] == 1932
    assert body["winning_team"] == "hidden_king"
    assert body["leaver_count"] == 0
    assert body["model_version"] == "logistic-20261129T1405Z"
    assert body["start_time"] == "2026-11-26T01:34:55Z"
    assert body["snapshot_times"] == [180, 360, 1932]
    assert body["points"][0]["time_s"] == 0
    assert body["points"][-1]["time_s"] == 1932
    assert all(0 <= point["p_hidden_king_win"] <= 1 for point in body["points"])
    assert body["objectives"][0] == {
        "time_s": 437,
        "objective": "Tier1Lane3",
        "tier": "guardians",
        "destroyer_team": "hidden_king",
    }
    assert body["mid_boss"][1] == {"time_s": 1681, "team_killed": "archmother", "team_claimed": "hidden_king"}


def test_response_uses_the_new_team_names_only(models_dir: Path) -> None:
    text = client_for(models_dir).get(f"/api/matches/{MATCH_ID}/timeline").text.lower()

    assert "amber" not in text
    assert "sapphire" not in text


def test_match_not_available_is_404_with_the_delay_note(models_dir: Path) -> None:
    source = FakeSource(MatchNotAvailableError(146189911))

    response = client_for(models_dir, source).get("/api/matches/146189911/timeline")

    assert response.status_code == 404
    assert response.json()["detail"]["error"] == "not_available"
    assert "7 hours" in response.json()["detail"]["message"]


def test_street_brawl_is_422_not_standard(models_dir: Path) -> None:
    source = FakeSource(NotStandardMatchError(145555897, "StreetBrawl"))

    response = client_for(models_dir, source).get("/api/matches/145555897/timeline")

    assert response.status_code == 422
    assert response.json()["detail"]["error"] == "not_standard"
    assert "StreetBrawl" in response.json()["detail"]["message"]


@pytest.mark.parametrize(
    "error",
    [ApiRequestError("/v1/matches/metadata", 500, "boom"), httpx.ConnectError("down")],
)
def test_deadlock_api_failure_is_502(models_dir: Path, error: Exception) -> None:
    response = client_for(models_dir, FakeSource(error)).get(f"/api/matches/{MATCH_ID}/timeline")

    assert response.status_code == 502
    assert response.json()["detail"]["error"] == "upstream"


def test_no_promoted_model_is_503_without_loading_the_match(tmp_path: Path) -> None:
    source = FakeSource()
    client = client_for(tmp_path / "models", source)

    timeline = client.get(f"/api/matches/{MATCH_ID}/timeline")
    model = client.get("/api/model")

    assert timeline.status_code == 503
    assert timeline.json()["detail"]["error"] == "no_model"
    assert model.status_code == 503
    assert source.loaded == []


@pytest.mark.parametrize("match_id", ["0", "-5", "abc"])
def test_invalid_match_ids_are_rejected_before_loading(models_dir: Path, match_id: str) -> None:
    source = FakeSource()

    response = client_for(models_dir, source).get(f"/api/matches/{match_id}/timeline")

    assert response.status_code == 422
    assert isinstance(response.json()["detail"], list)
    assert source.loaded == []


def test_model_endpoint_returns_the_current_version_and_test_scores(models_dir: Path) -> None:
    body = client_for(models_dir).get("/api/model").json()

    assert body["version"] == "logistic-20261129T1405Z"
    assert body["kind"] == "logistic"
    assert body["created_at"] == "2026-11-29T14:05:00+00:00"
    assert set(body["test_scores"]) == {"log_loss", "brier", "accuracy", "matches"}
    assert 0 < body["test_scores"]["log_loss"] < 0.7


def test_model_is_loaded_once_when_the_app_is_created(models_dir: Path) -> None:
    store = ModelStore(models_dir)
    client = TestClient(create_app(store, FakeSource()))
    (models_dir / "current.json").rename(models_dir / "current.json.away")
    try:
        response = client.get("/api/model")
    finally:
        (models_dir / "current.json.away").rename(models_dir / "current.json")

    assert response.status_code == 200


def test_parser_defaults() -> None:
    args = build_parser().parse_args([])

    assert (args.host, args.port, args.data_dir, args.models_dir) == ("127.0.0.1", 8000, None, None)
