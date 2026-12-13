import json
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from types import TracebackType
from typing import Any, Self

import httpx

from predictlock.api_client.budget import ReadBudget
from predictlock.api_client.settings import ApiSettings

FULL_MATCH_INCLUDES = (
    "info",
    "more_info",
    "objectives",
    "mid_boss",
    "player_info",
    "player_items",
    "player_stats",
    "player_death_details",
)
RETRYABLE_STATUSES = frozenset({429, 500, 502, 503, 504})
NOT_FOUND = 404
READ_COST_HEADER = "x-ch-read-compressed-bytes"
METADATA_PATH = "/v1/matches/metadata"
HEROES_PATH = "/v1/assets/heroes"
ITEMS_PATH = "/v1/assets/items"
STEAM_PROFILES_PATH = "/v1/players/steam"


@dataclass(frozen=True)
class MatchQuery:
    started_from: datetime
    started_before: datetime
    limit: int
    includes: tuple[str, ...] = FULL_MATCH_INCLUDES

    def to_params(self) -> dict[str, str | int]:
        return {
            "game_mode": "normal",
            "match_mode": "ranked,unranked",
            "min_unix_timestamp": int(self.started_from.timestamp()),
            "max_unix_timestamp": int(self.started_before.timestamp()),
            "order_by": "match_id",
            "order_direction": "asc",
            "limit": self.limit,
            "format": "ndjson",
            **{f"include_{name}": "true" for name in self.includes},
        }


@dataclass(frozen=True)
class MatchBatch:
    lines: list[bytes]
    read_compressed_bytes: int


@dataclass(frozen=True)
class PatchNote:
    title: str
    published_at: datetime
    link: str


class ApiRequestError(Exception):
    def __init__(self, path: str, status_code: int, body: str) -> None:
        super().__init__(f"{path} returned {status_code}: {body[:300]}")
        self.status_code = status_code


class DeadlockApiClient:
    def __init__(
        self,
        settings: ApiSettings | None = None,
        budget: ReadBudget | None = None,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
        max_attempts: int = 6,
    ) -> None:
        settings = settings or ApiSettings.from_env()
        headers = {"User-Agent": settings.user_agent}
        if settings.api_key:
            headers["X-API-KEY"] = settings.api_key
        self._http = httpx.Client(
            base_url=settings.base_url, headers=headers, timeout=settings.timeout_s, transport=transport
        )
        self._budget = budget or ReadBudget()
        self._sleep = sleep
        self._max_attempts = max_attempts

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None
    ) -> None:
        self.close()

    def close(self) -> None:
        self._http.close()

    def budget_spent_mb(self) -> float:
        return self._budget.spent_mb()

    def fetch_matches(self, query: MatchQuery) -> MatchBatch:
        return self._fetch_metadata(query.to_params())

    def fetch_match(self, match_id: int) -> bytes | None:
        params = {
            "game_mode": "normal",
            "match_mode": "ranked,unranked",
            **_by_id_params(match_id, FULL_MATCH_INCLUDES),
        }
        lines = self._fetch_metadata(params, missing_ok=True).lines
        return lines[0] if lines else None

    def match_game_mode(self, match_id: int) -> str | None:
        lines = self._fetch_metadata(_by_id_params(match_id, ("info",)), missing_ok=True).lines
        return json.loads(lines[0])["game_mode"] if lines else None

    def big_patch_days(self) -> list[datetime]:
        days = self._get("/v1/patches/big-days").json()
        return sorted(datetime.fromisoformat(day) for day in days)

    def recent_patches(self) -> list[PatchNote]:
        return [_patch_note(item) for item in self._get("/v2/patches").json()]

    def hero_assets(self) -> list[dict[str, Any]]:
        return self._get(HEROES_PATH).json()

    def item_assets(self) -> list[dict[str, Any]]:
        return self._get(ITEMS_PATH).json()

    def steam_names(self, account_ids: list[int]) -> dict[int, str]:
        if not account_ids:
            return {}
        profiles = self._get(STEAM_PROFILES_PATH, {"account_ids": ",".join(map(str, account_ids))}).json()
        return {
            int(profile["account_id"]): profile["personaname"] for profile in profiles if profile.get("personaname")
        }

    def _fetch_metadata(self, params: dict[str, str | int], missing_ok: bool = False) -> MatchBatch:
        self._budget.wait_for_room()
        response = self._get(METADATA_PATH, params, accepted=frozenset({NOT_FOUND}) if missing_ok else frozenset())
        read_bytes = int(response.headers.get(READ_COST_HEADER, "0"))
        self._budget.charge(read_bytes)
        if response.status_code == NOT_FOUND:
            return MatchBatch(lines=[], read_compressed_bytes=read_bytes)
        lines = [line for line in response.content.splitlines() if line.strip()]
        return MatchBatch(lines=lines, read_compressed_bytes=read_bytes)

    def _get(
        self, path: str, params: dict[str, str | int] | None = None, accepted: frozenset[int] = frozenset()
    ) -> httpx.Response:
        attempt = 1
        while True:
            try:
                response = self._http.get(path, params=params)
            except httpx.TransportError:
                if attempt >= self._max_attempts:
                    raise
                self._sleep(_backoff_s(attempt))
                attempt += 1
                continue
            if response.status_code == 200 or response.status_code in accepted:
                return response
            if response.status_code not in RETRYABLE_STATUSES or attempt >= self._max_attempts:
                raise ApiRequestError(path, response.status_code, response.text)
            self._sleep(_retry_delay_s(response, attempt))
            attempt += 1


def _by_id_params(match_id: int, includes: tuple[str, ...]) -> dict[str, str | int]:
    return {
        "match_ids": match_id,
        "limit": 1,
        "format": "ndjson",
        **{f"include_{name}": "true" for name in includes},
    }


def _patch_note(item: dict[str, Any]) -> PatchNote:
    return PatchNote(
        title=item["title"].strip(),
        published_at=datetime.fromisoformat(item["pub_date"]),
        link=item["link"],
    )


def _retry_delay_s(response: httpx.Response, attempt: int) -> float:
    retry_after = response.headers.get("retry-after")
    if response.status_code == 429 and retry_after is not None:
        return float(retry_after)
    return _backoff_s(attempt)


def _backoff_s(attempt: int) -> float:
    return min(2.0**attempt, 60.0)
