from typing import Annotated, Protocol

import httpx
from fastapi import FastAPI, HTTPException, Path

from predictlock.api_client import ApiRequestError
from predictlock.model.store import ModelStore, StoredModel
from predictlock.replay.source import MatchNotAvailableError, NotStandardMatchError, ReplayMatch
from predictlock.replay.timeline import build_timeline
from predictlock.server.schemas import ErrorDetail, ModelOut, ScoresOut, TimelineOut

MatchId = Annotated[int, Path(gt=0)]


class MatchSource(Protocol):
    def load(self, match_id: int) -> ReplayMatch: ...


def create_app(store: ModelStore, source: MatchSource) -> FastAPI:
    current = store.load_current()
    app = FastAPI(title="PredictLock")

    @app.get("/api/model", response_model=ModelOut)
    def get_model() -> ModelOut:
        return model_out(require_model(current))

    @app.get("/api/matches/{match_id}/timeline", response_model=TimelineOut)
    def get_timeline(match_id: MatchId) -> TimelineOut:
        stored = require_model(current)
        replay = load_match(source, match_id)
        return TimelineOut.model_validate(build_timeline(replay, stored.model, stored.meta.version))

    return app


def require_model(current: StoredModel | None) -> StoredModel:
    if current is None:
        raise api_error(
            503, "no_model", "No model is promoted yet. Run python -m predictlock.model promote VERSION first."
        )
    return current


def load_match(source: MatchSource, match_id: int) -> ReplayMatch:
    try:
        return source.load(match_id)
    except MatchNotAvailableError as error:
        raise api_error(
            404,
            "not_available",
            f"Match {match_id} isn't available yet. Full match data can take up to about 7 hours to appear "
            "after a match ends, so try again later, and check the ID.",
        ) from error
    except NotStandardMatchError as error:
        raise api_error(
            422,
            "not_standard",
            f"Match {match_id} is a {error.game_mode} match. Only standard 6v6 matches can be replayed.",
        ) from error
    except (ApiRequestError, httpx.HTTPError) as error:
        raise api_error(502, "upstream", f"deadlock-api didn't answer for match {match_id}: {error}") from error


def model_out(stored: StoredModel) -> ModelOut:
    meta = stored.meta
    overall = meta.scores.overall
    return ModelOut(
        version=meta.version,
        kind=meta.kind.value,
        created_at=meta.created_at,
        test_scores=ScoresOut(
            log_loss=overall.log_loss, brier=overall.brier, accuracy=overall.accuracy, matches=overall.matches
        ),
    )


def api_error(status_code: int, error: str, message: str) -> HTTPException:
    return HTTPException(status_code=status_code, detail=ErrorDetail(error=error, message=message).model_dump())
