import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import httpx
from fastapi import FastAPI

from predictlock.api_client.assets import OBJECTIVE_ASSET_FILES, HeroImage

BASE_URL = "http://demo"


async def export_demo(app: FastAPI, match_ids: Sequence[int], output: Path) -> list[Path]:
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url=BASE_URL) as client:
        files = {
            f"matches/{match_id}.json": await _content(client, f"/api/matches/{match_id}/timeline")
            for match_id in match_ids
        }
        timelines = [json.loads(content) for content in files.values()]
        for name in ("model", "heroes", "items"):
            files[f"{name}.json"] = await _content(client, f"/api/{name}")
        heroes = json.loads(files["heroes.json"])
        items = json.loads(files["items.json"])
        for asset, file in OBJECTIVE_ASSET_FILES.items():
            files[f"objectives/{asset}{file.suffix}"] = await _content(client, f"/api/assets/objectives/{asset}")
        for hero_id in sorted(_hero_ids(timelines)):
            files[f"heroes/{hero_id}.webp"] = await _content(
                client, f"/api/assets/heroes/{hero_id}/{HeroImage.PORTRAIT}"
            )
        for item_id in sorted(_item_ids(timelines, heroes, items)):
            image = await client.get(f"/api/assets/items/{item_id}")
            if image.status_code != httpx.codes.NOT_FOUND:
                files[f"items/{item_id}.webp"] = image.raise_for_status().content
    return [_write(output / name, content) for name, content in files.items()]


async def _content(client: httpx.AsyncClient, path: str) -> bytes:
    response = await client.get(path)
    response.raise_for_status()
    return response.content


def _hero_ids(timelines: list[dict[str, Any]]) -> set[int]:
    return {player["hero_id"] for timeline in timelines for player in timeline["players"]}


def _item_ids(timelines: list[dict[str, Any]], heroes: list[dict[str, Any]], items: list[dict[str, Any]]) -> set[int]:
    played = _hero_ids(timelines)
    abilities = {ability for hero in heroes if hero["id"] in played for ability in hero["abilities"]}
    bought = {event["item_id"] for timeline in timelines for event in timeline["item_events"]}
    return (abilities | bought) & {item["id"] for item in items}


def _write(path: Path, content: bytes) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return path
