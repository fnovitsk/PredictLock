import json
from collections.abc import AsyncIterator
from dataclasses import dataclass
from enum import StrEnum
from types import TracebackType
from typing import Any, Self

import httpx

from predictlock.api_client.settings import ApiSettings
from predictlock.teams import LIVE_TEAM_NUMBERS, Team

LIVE_QUERY_PATH = "/v1/matches/demo/live/query"
NOT_IN_GAME_MARKER = "k_eNotInGame"
INVALID_QUERY_MARKER = "Invalid query"
TOO_MANY_REQUESTS = 429
TEAM_COLUMNS = frozenset({"team", "winning_team", "killer_team"})
ENUM_COLUMNS = frozenset({"game_state", "street_brawl_state"})


class LiveQuery(StrEnum):
    PLAYERS = "players"
    OBJECTIVES = "objectives"
    RULES = "rules"
    EVENTS = "events"


def _objective_entities(kind: str, table: str) -> str:
    return (
        f"SELECT '{kind}' AS kind, tick, entity_index AS entity, delta_type AS delta, "
        '"m_iTeamNum" AS team, "m_iLane" AS lane, "m_lifeState" AS life_state, "m_iHealth" AS health, '
        f"CAST(NULL AS BIGINT) AS bosses_alive, CAST(NULL AS BIGINT) AS score FROM {table}"
    )


def _event(source: str, table: str, columns: dict[str, str]) -> str:
    names = ("team", "objective_class", "mask_bit", "rejuv_event", "killer_team", "victim", "attacker")
    selected = ", ".join(f"CAST({columns.get(name, 'NULL')} AS BIGINT) AS {name}" for name in names)
    return f"SELECT '{source}' AS source, tick, {selected} FROM {table}"


LIVE_QUERIES: dict[LiveQuery, str] = {
    LiveQuery.PLAYERS: (
        'SELECT tick, entity_index AS entity, "m_iTeamNum" AS team, "m_hHeroPawn" AS pawn, '
        '"m_PlayerDataGlobal__m_nHeroID" AS hero_id, "m_PlayerDataGlobal__m_iGoldNetWorth" AS net_worth, '
        '"m_PlayerDataGlobal__m_iPlayerKills" AS kills, "m_PlayerDataGlobal__m_iDeaths" AS deaths, '
        '"m_PlayerDataGlobal__m_iPlayerAssists" AS assists, "m_PlayerDataGlobal__m_iLevel" AS level, '
        '"m_PlayerDataGlobal__m_bAlive" AS alive, "m_PlayerDataGlobal__m_iHeroDamage" AS player_damage, '
        '"m_PlayerDataGlobal__m_iHeroHealing" AS player_healing, '
        '"m_PlayerDataGlobal__m_iLastHits" AS last_hits, "m_PlayerDataGlobal__m_iDenies" AS denies, '
        '"m_PlayerDataGlobal__m_iObjectiveDamage" AS objective_damage, "m_iszPlayerName" AS name '
        "FROM CCitadelPlayerController"
    ),
    LiveQuery.OBJECTIVES: " UNION ALL ".join(
        [
            _objective_entities("guardian", "CNPC_TrooperBoss"),
            _objective_entities("walker", "CNPC_Boss_Tier2"),
            _objective_entities("base_guardian", "CNPC_BarrackBoss"),
            _objective_entities("patron", "CNPC_Boss_Tier3"),
            "SELECT 'team' AS kind, tick, entity_index AS entity, delta_type AS delta, "
            '"m_iTeamNum" AS team, CAST(NULL AS BIGINT) AS lane, CAST(NULL AS BIGINT) AS life_state, '
            'CAST(NULL AS BIGINT) AS health, CAST("m_nBossesAlive" AS BIGINT) AS bosses_alive, '
            'CAST("m_iScore" AS BIGINT) AS score FROM CCitadelTeam',
        ]
    ),
    LiveQuery.RULES: (
        'SELECT tick, "m_pGameRules__m_flGameStartTime" AS game_start, '
        '"m_pGameRules__m_nTotalPausedTicks" AS paused_ticks, "m_pGameRules__m_nPauseStartTick" AS pause_start_tick, '
        '"m_pGameRules__m_bGamePaused" AS paused, '
        '"m_pGameRules__m_eGameState" AS game_state, "m_pGameRules__m_iWinningTeam" AS winning_team, '
        '"m_pGameRules__m_iMidbossKillCount" AS mid_boss_kills, '
        '"m_pGameRules__m_iAmberRejuvCount" AS hidden_king_rejuv_holders, '
        '"m_pGameRules__m_iSapphireRejuvCount" AS archmother_rejuv_holders, '
        '"m_pGameRules__m_tStreetBrawl__m_eStreetBrawlState" AS street_brawl_state '
        "FROM CCitadelGameRulesProxy"
    ),
    LiveQuery.EVENTS: " UNION ALL ".join(
        [
            _event(
                "boss_killed",
                "BossKilledEvent",
                {
                    "team": "objective_team",
                    "objective_class": "entity_killed_class",
                    "mask_bit": "objective_mask_change",
                },
            ),
            _event(
                "rejuv_status",
                "RejuvStatusEvent",
                {"team": "user_team", "rejuv_event": "event_type", "killer_team": "killing_team"},
            ),
            _event("game_over", "GameOverEvent", {"team": "winning_team"}),
            _event(
                "hero_killed",
                "HeroKilledEvent",
                {"team": "victim_team_number", "victim": "entindex_victim", "attacker": "entindex_attacker"},
            ),
        ]
    ),
}


@dataclass(frozen=True)
class LiveRow:
    query: LiveQuery
    values: dict[str, Any]

    @property
    def tick(self) -> int:
        return int(self.values["tick"])


@dataclass(frozen=True)
class RelayWaiting:
    message: str


LiveItem = LiveRow | RelayWaiting


class LiveStreamError(Exception):
    pass


class NotInGameError(LiveStreamError):
    def __init__(self, match_id: int) -> None:
        super().__init__(f"match {match_id} is not being played")
        self.match_id = match_id


class InvalidLiveQueryError(LiveStreamError):
    pass


class LiveRateLimitedError(LiveStreamError):
    def __init__(self, retry_after_s: float) -> None:
        super().__init__(f"live queries are rate limited for {retry_after_s:.0f} s")
        self.retry_after_s = retry_after_s


class LiveStreamDroppedError(LiveStreamError):
    pass


class LiveRequestError(LiveStreamError):
    def __init__(self, status_code: int, body: str) -> None:
        super().__init__(f"{LIVE_QUERY_PATH} returned {status_code}: {body[:300]}")
        self.status_code = status_code


class LiveStreamClient:
    def __init__(self, settings: ApiSettings | None = None, transport: httpx.AsyncBaseTransport | None = None) -> None:
        settings = settings or ApiSettings.from_env()
        headers = {"User-Agent": settings.user_agent}
        if settings.api_key:
            headers["X-API-KEY"] = settings.api_key
        self._http = httpx.AsyncClient(
            base_url=settings.base_url,
            headers=headers,
            timeout=httpx.Timeout(30.0, read=180.0),
            transport=transport,
        )

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None
    ) -> None:
        await self.close()

    async def close(self) -> None:
        await self._http.aclose()

    async def stream(self, match_id: int, query: LiveQuery) -> AsyncIterator[LiveItem]:
        params = {"match_id": match_id, "query": LIVE_QUERIES[query]}
        try:
            async with self._http.stream("GET", LIVE_QUERY_PATH, params=params) as response:
                if response.status_code != 200:
                    raise _request_error(match_id, response.status_code, await _body(response), response.headers)
                async for item in _items(query, response.aiter_lines()):
                    yield item
        except (httpx.RemoteProtocolError, httpx.ReadError, httpx.ReadTimeout) as error:
            raise LiveStreamDroppedError(str(error)) from error


async def _body(response: httpx.Response) -> str:
    return (await response.aread()).decode("utf-8", "replace")


async def _items(query: LiveQuery, lines: AsyncIterator[str]) -> AsyncIterator[LiveItem]:
    event = "message"
    async for line in lines:
        if line.startswith("event:"):
            event = line.removeprefix("event:").strip()
        elif line.startswith("data:"):
            data = line.removeprefix("data:").strip()
            if event == "end":
                return
            yield _item(query, event, data)
            event = "message"
    raise LiveStreamDroppedError("stream closed without an end event")


def _item(query: LiveQuery, event: str, data: str) -> LiveItem:
    if event == "status":
        return RelayWaiting(message=json.loads(data).get("message", ""))
    if event == "error":
        raise _error_event(data)
    return LiveRow(query=query, values=_neutral_values(json.loads(data)))


def _error_event(data: str) -> LiveStreamError:
    if INVALID_QUERY_MARKER in data:
        return InvalidLiveQueryError(data[:300])
    return LiveRequestError(int(json.loads(data).get("status", 0)), data)


def _neutral_values(values: dict[str, Any]) -> dict[str, Any]:
    return {name: _neutral_value(name, value) for name, value in values.items()}


def _neutral_value(name: str, value: Any) -> Any:
    if name in TEAM_COLUMNS:
        return _team(value)
    if name in ENUM_COLUMNS and isinstance(value, str):
        return int.from_bytes(bytes.fromhex(value), "little")
    return value


def _team(value: Any) -> Team | None:
    return LIVE_TEAM_NUMBERS.get(int(value)) if value is not None else None


def _request_error(match_id: int, status_code: int, body: str, headers: httpx.Headers) -> LiveStreamError:
    if NOT_IN_GAME_MARKER in body:
        return NotInGameError(match_id)
    if status_code == TOO_MANY_REQUESTS:
        return LiveRateLimitedError(float(headers.get("retry-after", "60")))
    if INVALID_QUERY_MARKER in body:
        return InvalidLiveQueryError(body[:300])
    return LiveRequestError(status_code, body)
