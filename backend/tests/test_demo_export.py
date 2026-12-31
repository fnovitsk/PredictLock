import asyncio
import json
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI

from predictlock.assets.cache import AssetCache
from predictlock.assets.names import PlayerNameCache
from predictlock.demo.export import export_demo
from predictlock.ingest.paths import DataPaths
from predictlock.model.store import ModelStore
from predictlock.server.app import create_app
from test_assets import INFERNUS, CountingFetcher, FakeHeroSource
from test_live_session import FakeSource as FakeLiveSource
from test_player_names import AccountSource, FakeProfiles
from test_server import MATCH_ID, MATCHES


def demo_app(models_dir: Path, tmp_path: Path, profiles: FakeProfiles) -> FastAPI:
    paths = DataPaths(tmp_path / "data")
    heroes = [{**INFERNUS, "id": player["hero_id"]} for player in MATCHES[MATCH_ID]["players"]]
    return create_app(
        ModelStore(models_dir),
        AccountSource(),
        FakeLiveSource({}),
        assets=AssetCache(fetcher=CountingFetcher(), hero_source=FakeHeroSource(heroes), paths=paths),
        names=PlayerNameCache(source=profiles, paths=paths),
    )


def test_export_writes_the_matches_lists_and_images(models_dir: Path, tmp_path: Path) -> None:
    output = tmp_path / "demo"

    written = asyncio.run(export_demo(demo_app(models_dir, tmp_path, FakeProfiles()), [MATCH_ID], output))

    names = {path.relative_to(output).as_posix() for path in written}
    assert all(path.is_file() for path in written)
    assert {"model.json", "heroes.json", "items.json", f"matches/{MATCH_ID}.json"} <= names
    assert {"objectives/guardian.svg", "objectives/patron_archmother.webp"} <= names
    assert "items/11.webp" not in names
    assert {f"heroes/{player['hero_id']}.webp" for player in MATCHES[MATCH_ID]["players"]} <= names


def test_export_leaves_out_player_names_and_accounts(models_dir: Path, tmp_path: Path) -> None:
    profiles = FakeProfiles()
    output = tmp_path / "demo"

    asyncio.run(export_demo(demo_app(models_dir, tmp_path, profiles), [MATCH_ID], output))

    text = (output / "matches" / f"{MATCH_ID}.json").read_text(encoding="utf-8")
    assert profiles.asked == []
    assert "account" not in text
    assert all(player["name"] is None for player in json.loads(text)["players"])


def test_export_writes_nothing_when_a_request_fails(models_dir: Path, tmp_path: Path) -> None:
    app = create_app(ModelStore(models_dir), AccountSource(), FakeLiveSource({}))

    with pytest.raises(httpx.HTTPStatusError):
        asyncio.run(export_demo(app, [MATCH_ID], tmp_path / "demo"))

    assert not (tmp_path / "demo").exists()
