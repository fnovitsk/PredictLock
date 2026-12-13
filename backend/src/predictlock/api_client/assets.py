from dataclasses import dataclass
from enum import StrEnum
from types import TracebackType
from typing import Any, Self

import httpx

from predictlock.api_client.client import ApiRequestError
from predictlock.api_client.settings import DEFAULT_USER_AGENT
from predictlock.teams import Team

ASSET_BUCKET_URL = "https://assets-bucket.deadlock-api.com/assets-api-res/"
ASSET_TIMEOUT_S = 30.0
SVG = "image/svg+xml"
WEBP = "image/webp"


class ObjectiveAsset(StrEnum):
    GUARDIAN = "guardian"
    WALKER = "walker"
    MID_BOSS = "mid_boss"
    PATRON_HIDDEN_KING = f"patron_{Team.HIDDEN_KING}"
    PATRON_ARCHMOTHER = f"patron_{Team.ARCHMOTHER}"


@dataclass(frozen=True)
class AssetFile:
    bucket_path: str
    media_type: str

    @property
    def suffix(self) -> str:
        return self.bucket_path[self.bucket_path.rindex(".") :]


OBJECTIVE_ASSET_FILES: dict[ObjectiveAsset, AssetFile] = {
    ObjectiveAsset.GUARDIAN: AssetFile("icons/minimap/objective_icon_t1.svg", SVG),
    ObjectiveAsset.WALKER: AssetFile("icons/minimap/objective_icon_t2.svg", SVG),
    ObjectiveAsset.MID_BOSS: AssetFile("icons/hud/icons/rejuvenator.svg", SVG),
    ObjectiveAsset.PATRON_HIDDEN_KING: AssetFile("images/npcs/patron_hiddenking.webp", WEBP),
    ObjectiveAsset.PATRON_ARCHMOTHER: AssetFile("images/npcs/patron_archmother.webp", WEBP),
}


class HeroImage(StrEnum):
    PORTRAIT = "portrait"


HERO_IMAGE_KEYS: dict[HeroImage, str] = {HeroImage.PORTRAIT: "icon_image_small_webp"}


HERO_ABILITY_KEYS = ("signature1", "signature2", "signature3", "signature4")


@dataclass(frozen=True)
class HeroInfo:
    id: int
    name: str
    color: str | None
    images: dict[HeroImage, AssetFile]
    abilities: list[str]


class ItemKind(StrEnum):
    UPGRADE = "upgrade"
    ABILITY = "ability"


@dataclass(frozen=True)
class ItemInfo:
    id: int
    class_name: str
    name: str
    kind: ItemKind
    slot: str | None
    tier: int | None
    cost: int | None
    image: AssetFile | None


def parse_heroes(raw: list[dict[str, Any]]) -> list[HeroInfo]:
    return [
        HeroInfo(
            id=int(hero["id"]),
            name=str(hero["name"]),
            color=(hero.get("colors") or {}).get("style_hex"),
            images=_hero_images(hero.get("images") or {}),
            abilities=_hero_abilities(hero.get("items") or {}),
        )
        for hero in raw
    ]


def parse_items(raw: list[dict[str, Any]]) -> list[ItemInfo]:
    kinds = {kind.value: kind for kind in ItemKind}
    return [
        ItemInfo(
            id=int(item["id"]),
            class_name=str(item.get("class_name") or ""),
            name=str(item.get("name") or item.get("class_name") or item["id"]),
            kind=kinds[item["type"]],
            slot=item.get("item_slot_type"),
            tier=_optional_int(item.get("item_tier")),
            cost=_optional_int(item.get("cost")),
            image=_bucket_file(item.get("shop_image_webp")) or _bucket_file(item.get("image_webp")),
        )
        for item in raw
        if item.get("type") in kinds
    ]


def _hero_abilities(items: dict[str, Any]) -> list[str]:
    return [str(items[key]) for key in HERO_ABILITY_KEYS if items.get(key)]


def _optional_int(value: object) -> int | None:
    return int(value) if isinstance(value, int | float) else None


def _hero_images(images: dict[str, Any]) -> dict[HeroImage, AssetFile]:
    files = {kind: _bucket_file(images.get(key)) for kind, key in HERO_IMAGE_KEYS.items()}
    return {kind: file for kind, file in files.items() if file is not None}


def _bucket_file(url: object) -> AssetFile | None:
    if not isinstance(url, str) or not url.startswith(ASSET_BUCKET_URL) or not url.endswith(".webp"):
        return None
    return AssetFile(url.removeprefix(ASSET_BUCKET_URL), WEBP)


class AssetClient:
    def __init__(self, transport: httpx.BaseTransport | None = None) -> None:
        self._http = httpx.Client(
            base_url=ASSET_BUCKET_URL,
            headers={"User-Agent": DEFAULT_USER_AGENT},
            timeout=ASSET_TIMEOUT_S,
            transport=transport,
        )

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None
    ) -> None:
        self.close()

    def close(self) -> None:
        self._http.close()

    def fetch(self, file: AssetFile) -> bytes:
        response = self._http.get(file.bucket_path)
        if response.status_code != 200:
            raise ApiRequestError(file.bucket_path, response.status_code, response.text)
        return response.content
