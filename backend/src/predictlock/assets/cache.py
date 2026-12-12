import json
import os
import tempfile
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from predictlock.api_client.assets import (
    OBJECTIVE_ASSET_FILES,
    WEBP,
    AssetFile,
    HeroImage,
    HeroInfo,
    ObjectiveAsset,
    parse_heroes,
)
from predictlock.ingest.paths import DataPaths


class AssetFetcher(Protocol):
    def fetch(self, file: AssetFile) -> bytes: ...


class HeroListSource(Protocol):
    def hero_assets(self) -> list[dict[str, Any]]: ...


class UnknownHeroError(Exception):
    def __init__(self, hero_id: int) -> None:
        super().__init__(f"deadlock-api has no hero with id {hero_id}")
        self.hero_id = hero_id


@dataclass(frozen=True)
class CachedAsset:
    content: bytes
    media_type: str


@dataclass(frozen=True)
class AssetCache:
    fetcher: AssetFetcher
    hero_source: HeroListSource
    paths: DataPaths = field(default_factory=DataPaths)
    _lock: threading.RLock = field(default_factory=threading.RLock, compare=False, repr=False)

    @property
    def assets_dir(self) -> Path:
        return self.paths.root / "assets"

    @property
    def heroes_file(self) -> Path:
        return self.assets_dir / "heroes" / "heroes.json"

    def cache_file(self, asset: ObjectiveAsset) -> Path:
        return self.assets_dir / "objectives" / f"{asset}{OBJECTIVE_ASSET_FILES[asset].suffix}"

    def hero_image_file(self, hero_id: int, kind: HeroImage) -> Path:
        return self.assets_dir / "heroes" / f"{hero_id}_{kind}.webp"

    def objective(self, asset: ObjectiveAsset) -> CachedAsset:
        file = OBJECTIVE_ASSET_FILES[asset]
        with self._lock:
            return CachedAsset(self._cached_bytes(self.cache_file(asset), file), file.media_type)

    def heroes(self) -> list[HeroInfo]:
        with self._lock:
            if self.heroes_file.exists():
                return _heroes_from_json(json.loads(self.heroes_file.read_text(encoding="utf-8")))
            return self._refresh_heroes()

    def hero_image(self, hero_id: int, kind: HeroImage) -> CachedAsset:
        with self._lock:
            file = self._hero(hero_id).images.get(kind)
            if file is None:
                raise UnknownHeroError(hero_id)
            return CachedAsset(self._cached_bytes(self.hero_image_file(hero_id, kind), file), WEBP)

    def _hero(self, hero_id: int) -> HeroInfo:
        hero = _find(self.heroes(), hero_id) or _find(self._refresh_heroes(), hero_id)
        if hero is None:
            raise UnknownHeroError(hero_id)
        return hero

    def _refresh_heroes(self) -> list[HeroInfo]:
        heroes = parse_heroes(self.hero_source.hero_assets())
        _write_atomically(self.heroes_file, json.dumps(_heroes_to_json(heroes), indent=1).encode())
        return heroes

    def _cached_bytes(self, path: Path, file: AssetFile) -> bytes:
        if not path.exists():
            _write_atomically(path, self.fetcher.fetch(file))
        return path.read_bytes()


def _find(heroes: list[HeroInfo], hero_id: int) -> HeroInfo | None:
    return next((hero for hero in heroes if hero.id == hero_id), None)


def _heroes_to_json(heroes: list[HeroInfo]) -> list[dict[str, Any]]:
    return [
        {
            "id": hero.id,
            "name": hero.name,
            "color": hero.color,
            "images": {kind.value: file.bucket_path for kind, file in hero.images.items()},
        }
        for hero in heroes
    ]


def _heroes_from_json(items: list[dict[str, Any]]) -> list[HeroInfo]:
    return [
        HeroInfo(
            id=item["id"],
            name=item["name"],
            color=item["color"],
            images={HeroImage(kind): AssetFile(path, WEBP) for kind, path in item["images"].items()},
        )
        for item in items
    ]


def _write_atomically(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, partial_name = tempfile.mkstemp(dir=path.parent, prefix=f"{path.name}.", suffix=".part")
    partial = Path(partial_name)
    try:
        with os.fdopen(handle, "wb") as partial_file:
            partial_file.write(content)
        partial.replace(path)
    finally:
        partial.unlink(missing_ok=True)
