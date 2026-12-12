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


@dataclass(frozen=True)
class HeroInfo:
    id: int
    name: str
    color: str | None
    images: dict[HeroImage, AssetFile]


def parse_heroes(raw: list[dict[str, Any]]) -> list[HeroInfo]:
    return [
        HeroInfo(
            id=int(hero["id"]),
            name=str(hero["name"]),
            color=(hero.get("colors") or {}).get("style_hex"),
            images=_hero_images(hero.get("images") or {}),
        )
        for hero in raw
    ]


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
