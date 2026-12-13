import asyncio
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager, suppress
from typing import Annotated, Literal, Protocol

import httpx
from fastapi import FastAPI, HTTPException, Path, Response, WebSocket, WebSocketDisconnect

from predictlock.api_client import ApiRequestError
from predictlock.api_client.assets import HeroImage, HeroInfo, ItemInfo, ObjectiveAsset
from predictlock.assets.cache import CachedAsset, UnknownHeroError, UnknownItemError
from predictlock.live.session import (
    LiveFailureKind,
    LiveSession,
    LiveSessionRegistry,
    LiveSessionSettings,
    LiveStatus,
    LiveStreamSource,
    LiveSubscription,
    LiveUpdate,
)
from predictlock.model.store import ModelStore, StoredModel
from predictlock.replay.source import MatchNotAvailableError, NotStandardMatchError, ReplayMatch
from predictlock.replay.timeline import build_timeline
from predictlock.server.schemas import (
    ErrorDetail,
    HeroOut,
    ItemOut,
    LiveCheckOut,
    LiveErrorOut,
    LiveMessageOut,
    ModelOut,
    PlayerNameOut,
    ScoresOut,
    TimelineOut,
)

MatchId = Annotated[int, Path(gt=0)]
LIVE_CHECK_TIMEOUT_S = 20.0
NO_MODEL_MESSAGE = "No model is promoted yet. Run python -m predictlock.model promote VERSION first."
LIVE_ERROR_STATUS = {
    LiveFailureKind.NOT_LIVE: 404,
    LiveFailureKind.NOT_STANDARD: 422,
    LiveFailureKind.RATE_LIMITED: 429,
    LiveFailureKind.UPSTREAM: 502,
}
FINAL_STATUSES = frozenset({LiveStatus.ENDED, LiveStatus.FAILED})
INTERNAL_ERROR_CLOSE = 1011
ASSET_CACHE_CONTROL = "public, max-age=86400"


class MatchSource(Protocol):
    def load(self, match_id: int) -> ReplayMatch: ...


class AssetSource(Protocol):
    def objective(self, asset: ObjectiveAsset) -> CachedAsset: ...

    def heroes(self) -> list[HeroInfo]: ...

    def hero_image(self, hero_id: int, kind: HeroImage) -> CachedAsset: ...

    def items(self) -> list[ItemInfo]: ...

    def item_image(self, item_id: int) -> CachedAsset: ...

    def hero_abilities(self) -> dict[int, list[int]]: ...


class PlayerNameSource(Protocol):
    def names(self, match_id: int, accounts: dict[int, int]) -> dict[int, str]: ...


def create_app(
    store: ModelStore,
    source: MatchSource,
    live_source: LiveStreamSource,
    live_settings: LiveSessionSettings | None = None,
    live_check_timeout_s: float = LIVE_CHECK_TIMEOUT_S,
    assets: AssetSource | None = None,
    names: PlayerNameSource | None = None,
) -> FastAPI:
    current = store.load_current()
    registry = LiveSessionRegistry(live_source, current.model, current.meta.version, live_settings) if current else None

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        yield
        if registry is not None:
            await registry.close()

    app = FastAPI(title="PredictLock", lifespan=lifespan)

    @app.get("/api/model", response_model=ModelOut)
    def get_model() -> ModelOut:
        return model_out(require_model(current))

    @app.get("/api/matches/{match_id}/timeline", response_model=TimelineOut)
    def get_timeline(match_id: MatchId) -> TimelineOut:
        stored = require_model(current)
        replay = load_match(source, match_id)
        return TimelineOut.model_validate(build_timeline(replay, stored.model, stored.meta.version))

    @app.get("/api/matches/{match_id}/names", response_model=list[PlayerNameOut])
    def get_player_names(match_id: MatchId) -> list[PlayerNameOut]:
        cache = require_names(names)
        replay = load_match(source, match_id)
        found = load_asset(lambda: cache.names(match_id, replay.accounts), "player names")
        return [PlayerNameOut(slot=slot, name=name) for slot, name in sorted(found.items())]

    @app.get("/api/assets/objectives/{asset}")
    def get_objective_asset(asset: ObjectiveAsset) -> Response:
        return image_response(load_asset(lambda: require_assets(assets).objective(asset), str(asset)))

    @app.get("/api/heroes", response_model=list[HeroOut])
    def get_heroes() -> list[HeroOut]:
        cache = require_assets(assets)
        heroes = load_asset(cache.heroes, "hero list")
        abilities = load_asset(cache.hero_abilities, "item list")
        return [
            HeroOut(id=hero.id, name=hero.name, color=hero.color, abilities=abilities.get(hero.id, []))
            for hero in heroes
        ]

    @app.get("/api/items", response_model=list[ItemOut])
    def get_items() -> list[ItemOut]:
        items = load_asset(lambda: require_assets(assets).items(), "item list")
        return [ItemOut.model_validate(item) for item in items]

    @app.get("/api/assets/items/{item_id}")
    def get_item_image(item_id: Annotated[int, Path(gt=0)]) -> Response:
        return image_response(load_asset(lambda: require_assets(assets).item_image(item_id), f"item {item_id}"))

    @app.get("/api/assets/heroes/{hero_id}/{kind}")
    def get_hero_image(hero_id: Annotated[int, Path(gt=0)], kind: HeroImage) -> Response:
        return image_response(
            load_asset(lambda: require_assets(assets).hero_image(hero_id, kind), f"hero {hero_id} {kind}")
        )

    @app.get("/api/matches/{match_id}/live", response_model=LiveCheckOut)
    async def check_live(match_id: MatchId) -> LiveCheckOut:
        session = require_registry(registry).get(match_id)
        update = await settled_update(session, live_check_timeout_s)
        if update.failure is not None:
            raise api_error(LIVE_ERROR_STATUS[update.failure.kind], update.failure.kind.value, update.failure.message)
        return LiveCheckOut(match_id=match_id, status=update.status)

    @app.websocket("/api/live/{match_id}")
    async def follow_live(websocket: WebSocket, match_id: MatchId) -> None:
        await websocket.accept()
        if registry is None:
            await websocket.send_json(LiveErrorOut(error="no_model", message=NO_MODEL_MESSAGE).model_dump())
            await websocket.close(code=INTERNAL_ERROR_CLOSE)
            return
        async with registry.get(match_id).subscribe() as subscription:
            await stream_updates(websocket, subscription)

    return app


def require_registry(registry: LiveSessionRegistry | None) -> LiveSessionRegistry:
    if registry is None:
        raise api_error(503, "no_model", NO_MODEL_MESSAGE)
    return registry


async def settled_update(session: LiveSession, timeout_s: float) -> LiveUpdate:
    async with session.subscribe() as subscription:
        update = subscription.snapshot
        with suppress(TimeoutError):
            async with asyncio.timeout(timeout_s):
                while update.status is LiveStatus.CONNECTING:
                    update = await subscription.next()
        return update


async def stream_updates(websocket: WebSocket, subscription: LiveSubscription) -> None:
    tasks = {
        asyncio.create_task(send_updates(websocket, subscription)),
        asyncio.create_task(wait_for_disconnect(websocket)),
    }
    try:
        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.wait(tasks)


async def send_updates(websocket: WebSocket, subscription: LiveSubscription) -> None:
    update = subscription.snapshot
    await websocket.send_json(live_message("snapshot", update))
    while update.status not in FINAL_STATUSES:
        update = await subscription.next()
        await websocket.send_json(live_message("update", update))
    await websocket.close()


async def wait_for_disconnect(websocket: WebSocket) -> None:
    with suppress(WebSocketDisconnect):
        while True:
            await websocket.receive_text()


def live_message(kind: Literal["snapshot", "update"], update: LiveUpdate) -> dict[str, object]:
    failure = update.failure
    message = LiveMessageOut.model_validate(
        {
            **vars(update),
            "type": kind,
            "failure": ErrorDetail(error=failure.kind.value, message=failure.message) if failure else None,
        }
    )
    return message.model_dump(mode="json")


def require_assets(assets: AssetSource | None) -> AssetSource:
    if assets is None:
        raise api_error(503, "no_assets", "The server was started without an asset cache.")
    return assets


def require_names(names: PlayerNameSource | None) -> PlayerNameSource:
    if names is None:
        raise api_error(503, "no_names", "The server was started without a player name cache.")
    return names


def load_asset[T](load: Callable[[], T], description: str) -> T:
    try:
        return load()
    except UnknownHeroError as error:
        raise api_error(404, "unknown_hero", str(error)) from error
    except UnknownItemError as error:
        raise api_error(404, "unknown_item", str(error)) from error
    except (ApiRequestError, httpx.HTTPError) as error:
        raise api_error(502, "upstream", f"deadlock-api didn't send the {description}: {error}") from error


def image_response(cached: CachedAsset) -> Response:
    return Response(cached.content, media_type=cached.media_type, headers={"Cache-Control": ASSET_CACHE_CONTROL})


def require_model(current: StoredModel | None) -> StoredModel:
    if current is None:
        raise api_error(503, "no_model", NO_MODEL_MESSAGE)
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
