from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from predictlock.api_client import ApiRequestError
from predictlock.api_client.assets import (
    ASSET_BUCKET_URL,
    OBJECTIVE_ASSET_FILES,
    AssetClient,
    AssetFile,
    HeroImage,
    HeroInfo,
    ItemInfo,
    ItemKind,
    ObjectiveAsset,
    parse_heroes,
    parse_items,
)
from predictlock.assets.cache import AssetCache, CachedAsset, UnknownHeroError, UnknownItemError
from predictlock.ingest.paths import DataPaths
from predictlock.model.store import ModelStore
from predictlock.server.app import create_app
from test_live_session import FakeSource as FakeLiveSource
from test_server import FakeSource

SVG_BYTES = b"<svg xmlns='http://www.w3.org/2000/svg'/>"
INFERNUS = {
    "id": 1,
    "name": "Infernus",
    "colors": {"ui": [255, 70, 45], "style": [201, 60, 38], "style_hex": "#C93C26"},
    "images": {
        "icon_image_small": f"{ASSET_BUCKET_URL}images/heroes/inferno_sm.png",
        "icon_image_small_webp": f"{ASSET_BUCKET_URL}images/heroes/inferno_sm.webp",
    },
    "items": {"signature1": "inferno_flame", "signature2": "inferno_missing", "weapon_primary": "inferno_gun"},
}
FLAME = {"id": 11, "class_name": "inferno_flame", "name": "Flame Dash", "type": "ability", "hero": 1}
MAGAZINE = {
    "id": 21,
    "class_name": "upgrade_clip_size",
    "name": "Extended Magazine",
    "type": "upgrade",
    "item_slot_type": "weapon",
    "item_tier": 1,
    "cost": 800,
    "image_webp": f"{ASSET_BUCKET_URL}images/upgrades/mods_weapon/clip_size.webp",
    "shop_image_webp": f"{ASSET_BUCKET_URL}images/items/weapon/basic_magazine.webp",
}
GUN = {"id": 31, "class_name": "inferno_gun", "name": "Gun", "type": "weapon"}
SEVEN = {
    "id": 2,
    "name": "Seven",
    "images": {"icon_image_small_webp": f"{ASSET_BUCKET_URL}images/heroes/gigawatt_sm.webp"},
}


class FakeHeroSource:
    def __init__(self, *lists: list[dict[str, Any]]) -> None:
        self.lists = list(lists) or [[INFERNUS]]
        self.calls = 0

    def hero_assets(self) -> list[dict[str, Any]]:
        self.calls += 1
        return self.lists[min(self.calls, len(self.lists)) - 1]

    def item_assets(self) -> list[dict[str, Any]]:
        self.item_calls = getattr(self, "item_calls", 0) + 1
        return [FLAME, MAGAZINE, GUN]


class CountingFetcher:
    def __init__(self, error: Exception | None = None) -> None:
        self.error = error
        self.fetched: list[str] = []

    def fetch(self, file: AssetFile) -> bytes:
        self.fetched.append(file.bucket_path)
        if self.error is not None:
            raise self.error
        return SVG_BYTES


def test_asset_client_gets_the_file_from_the_bucket_without_an_api_key() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, content=SVG_BYTES)

    with AssetClient(transport=httpx.MockTransport(handler)) as client:
        content = client.fetch(OBJECTIVE_ASSET_FILES[ObjectiveAsset.WALKER])

    assert content == SVG_BYTES
    assert str(requests[0].url) == f"{ASSET_BUCKET_URL}icons/minimap/objective_icon_t2.svg"
    assert "x-api-key" not in requests[0].headers


def test_asset_client_raises_on_a_missing_file() -> None:
    with AssetClient(transport=httpx.MockTransport(lambda _: httpx.Response(404, text="nope"))) as client:
        with pytest.raises(ApiRequestError):
            client.fetch(OBJECTIVE_ASSET_FILES[ObjectiveAsset.GUARDIAN])


def test_every_objective_asset_has_a_file() -> None:
    assert set(OBJECTIVE_ASSET_FILES) == set(ObjectiveAsset)


def test_asset_names_use_the_new_team_names_only() -> None:
    names = " ".join(asset.value for asset in ObjectiveAsset)

    assert "patron_hidden_king" in names
    assert "patron_archmother" in names
    assert "amber" not in names and "sapphire" not in names


def test_cache_downloads_once_and_then_reads_from_disk(tmp_path: Path) -> None:
    fetcher = CountingFetcher()
    cache = AssetCache(fetcher=fetcher, hero_source=FakeHeroSource(), paths=DataPaths(tmp_path))

    first = cache.objective(ObjectiveAsset.MID_BOSS)
    second = cache.objective(ObjectiveAsset.MID_BOSS)

    assert first == second == CachedAsset(content=SVG_BYTES, media_type="image/svg+xml")
    assert fetcher.fetched == ["icons/hud/icons/rejuvenator.svg"]
    assert cache.cache_file(ObjectiveAsset.MID_BOSS) == tmp_path / "assets" / "objectives" / "mid_boss.svg"
    assert cache.cache_file(ObjectiveAsset.PATRON_ARCHMOTHER).name == "patron_archmother.webp"


def test_cache_writes_nothing_when_the_download_fails(tmp_path: Path) -> None:
    cache = AssetCache(
        fetcher=CountingFetcher(ApiRequestError("x", 500, "")), hero_source=FakeHeroSource(), paths=DataPaths(tmp_path)
    )

    with pytest.raises(ApiRequestError):
        cache.objective(ObjectiveAsset.WALKER)

    assert not cache.cache_file(ObjectiveAsset.WALKER).exists()


def asset_app(models_dir: Path, tmp_path: Path, fetcher: CountingFetcher) -> TestClient:
    cache = AssetCache(fetcher=fetcher, hero_source=FakeHeroSource(), paths=DataPaths(tmp_path))
    return TestClient(create_app(ModelStore(models_dir), FakeSource(), FakeLiveSource({}), assets=cache))


def test_route_serves_the_cached_image(models_dir: Path, tmp_path: Path) -> None:
    response = asset_app(models_dir, tmp_path, CountingFetcher()).get("/api/assets/objectives/guardian")

    assert response.status_code == 200
    assert response.content == SVG_BYTES
    assert response.headers["content-type"] == "image/svg+xml"
    assert "max-age" in response.headers["cache-control"]


def test_route_rejects_an_unknown_asset(models_dir: Path, tmp_path: Path) -> None:
    response = asset_app(models_dir, tmp_path, CountingFetcher()).get("/api/assets/objectives/shrine")

    assert response.status_code == 422


def test_route_reports_an_upstream_failure_as_502(models_dir: Path, tmp_path: Path) -> None:
    fetcher = CountingFetcher(httpx.ConnectError("down"))

    response = asset_app(models_dir, tmp_path, fetcher).get("/api/assets/objectives/walker")

    assert response.status_code == 502
    assert response.json()["detail"]["error"] == "upstream"


def test_route_without_a_cache_is_503(models_dir: Path) -> None:
    client = TestClient(create_app(ModelStore(models_dir), FakeSource(), FakeLiveSource({})))

    response = client.get("/api/assets/objectives/walker")

    assert response.status_code == 503


def hero_cache(tmp_path: Path, source: FakeHeroSource | None = None) -> AssetCache:
    return AssetCache(fetcher=CountingFetcher(), hero_source=source or FakeHeroSource(), paths=DataPaths(tmp_path))


def test_parse_heroes_keeps_id_name_color_and_the_webp_portrait() -> None:
    assert parse_heroes([INFERNUS, {"id": 3, "name": "No images"}]) == [
        HeroInfo(
            id=1,
            name="Infernus",
            color="#C93C26",
            images={HeroImage.PORTRAIT: AssetFile("images/heroes/inferno_sm.webp", "image/webp")},
            abilities=["inferno_flame", "inferno_missing"],
        ),
        HeroInfo(id=3, name="No images", color=None, images={}, abilities=[]),
    ]


def test_hero_list_is_fetched_once_and_kept_slim_on_disk(tmp_path: Path) -> None:
    source = FakeHeroSource()
    cache = hero_cache(tmp_path, source)

    first = cache.heroes()
    second = cache.heroes()

    assert first == second == parse_heroes([INFERNUS])
    assert source.calls == 1
    assert "style" not in cache.heroes_file.read_text(encoding="utf-8")


def test_hero_portrait_is_downloaded_once(tmp_path: Path) -> None:
    fetcher = CountingFetcher()
    cache = AssetCache(fetcher=fetcher, hero_source=FakeHeroSource(), paths=DataPaths(tmp_path))

    cache.hero_image(1, HeroImage.PORTRAIT)
    portrait = cache.hero_image(1, HeroImage.PORTRAIT)

    assert portrait.media_type == "image/webp"
    assert fetcher.fetched == ["images/heroes/inferno_sm.webp"]
    assert cache.hero_image_file(1, HeroImage.PORTRAIT).name == "1_portrait.webp"


def test_unknown_hero_refreshes_the_list_once(tmp_path: Path) -> None:
    source = FakeHeroSource([INFERNUS], [INFERNUS, SEVEN])
    cache = hero_cache(tmp_path, source)
    cache.heroes()

    cache.hero_image(2, HeroImage.PORTRAIT)

    assert source.calls == 2
    assert [hero.id for hero in cache.heroes()] == [1, 2]


def test_hero_missing_after_a_refresh_is_unknown(tmp_path: Path) -> None:
    with pytest.raises(UnknownHeroError):
        hero_cache(tmp_path).hero_image(99, HeroImage.PORTRAIT)


def hero_app(models_dir: Path, tmp_path: Path) -> TestClient:
    return TestClient(create_app(ModelStore(models_dir), FakeSource(), FakeLiveSource({}), assets=hero_cache(tmp_path)))


def test_heroes_route_lists_id_name_and_color(models_dir: Path, tmp_path: Path) -> None:
    response = hero_app(models_dir, tmp_path).get("/api/heroes")

    assert response.status_code == 200
    assert response.json() == [{"id": 1, "name": "Infernus", "color": "#C93C26", "abilities": [11]}]


def test_hero_portrait_route_serves_webp(models_dir: Path, tmp_path: Path) -> None:
    response = hero_app(models_dir, tmp_path).get("/api/assets/heroes/1/portrait")

    assert response.status_code == 200
    assert response.headers["content-type"] == "image/webp"


def test_unknown_hero_portrait_is_404(models_dir: Path, tmp_path: Path) -> None:
    response = hero_app(models_dir, tmp_path).get("/api/assets/heroes/99/portrait")

    assert response.status_code == 404
    assert response.json()["detail"]["error"] == "unknown_hero"


def test_parallel_portrait_requests_fetch_the_hero_list_once(tmp_path: Path) -> None:
    heroes = [{**INFERNUS, "id": hero_id} for hero_id in range(1, 13)]
    source = FakeHeroSource(heroes)
    cache = hero_cache(tmp_path, source)

    with ThreadPoolExecutor(max_workers=12) as pool:
        portraits = list(pool.map(lambda hero_id: cache.hero_image(hero_id, HeroImage.PORTRAIT), range(1, 13)))

    assert len(portraits) == 12
    assert source.calls == 1
    assert not list(cache.heroes_file.parent.glob("*.part"))


def test_parse_items_keeps_upgrades_and_abilities_only() -> None:
    assert parse_items([FLAME, MAGAZINE, GUN]) == [
        ItemInfo(
            id=11,
            class_name="inferno_flame",
            name="Flame Dash",
            kind=ItemKind.ABILITY,
            slot=None,
            tier=None,
            cost=None,
            image=None,
        ),
        ItemInfo(
            id=21,
            class_name="upgrade_clip_size",
            name="Extended Magazine",
            kind=ItemKind.UPGRADE,
            slot="weapon",
            tier=1,
            cost=800,
            image=AssetFile("images/items/weapon/basic_magazine.webp", "image/webp"),
        ),
    ]


def test_item_list_is_fetched_once(tmp_path: Path) -> None:
    source = FakeHeroSource()
    cache = hero_cache(tmp_path, source)

    assert cache.items() == cache.items() == parse_items([FLAME, MAGAZINE, GUN])
    assert source.item_calls == 1


def test_a_hero_list_cached_before_abilities_existed_is_refreshed(tmp_path: Path) -> None:
    source = FakeHeroSource()
    cache = hero_cache(tmp_path, source)
    cache.heroes_file.parent.mkdir(parents=True)
    cache.heroes_file.write_text('[{"id": 1, "name": "Infernus", "color": null, "images": {}}]', encoding="utf-8")

    assert cache.heroes()[0].abilities == ["inferno_flame", "inferno_missing"]
    assert source.calls == 1


def test_items_route_lists_upgrades_and_abilities(models_dir: Path, tmp_path: Path) -> None:
    response = hero_app(models_dir, tmp_path).get("/api/items")

    assert response.status_code == 200
    assert response.json()[1] == {
        "id": 21,
        "name": "Extended Magazine",
        "kind": "upgrade",
        "slot": "weapon",
        "tier": 1,
        "cost": 800,
    }


def test_item_image_route_serves_webp_and_404s_without_an_image(models_dir: Path, tmp_path: Path) -> None:
    client = hero_app(models_dir, tmp_path)

    assert client.get("/api/assets/items/21").headers["content-type"] == "image/webp"
    assert client.get("/api/assets/items/11").json()["detail"]["error"] == "unknown_item"


def test_item_without_an_image_is_unknown(tmp_path: Path) -> None:
    with pytest.raises(UnknownItemError):
        hero_cache(tmp_path).item_image(11)


def test_an_upgrade_without_shop_art_uses_its_old_icon() -> None:
    [item] = parse_items([{**MAGAZINE, "shop_image_webp": None}])

    assert item.image == AssetFile("images/upgrades/mods_weapon/clip_size.webp", "image/webp")
