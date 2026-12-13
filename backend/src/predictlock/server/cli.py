import argparse
from collections.abc import Sequence
from pathlib import Path

import uvicorn
from fastapi import FastAPI

from predictlock.api_client import DeadlockApiClient
from predictlock.api_client.assets import AssetClient
from predictlock.api_client.live import LiveStreamClient
from predictlock.assets.cache import AssetCache
from predictlock.assets.names import PlayerNameCache
from predictlock.ingest.paths import DataPaths
from predictlock.model.store import ModelStore
from predictlock.replay.source import ReplaySource
from predictlock.server.app import create_app

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8000


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    with DeadlockApiClient() as client, AssetClient() as asset_client:
        uvicorn.run(build_app(args, client, LiveStreamClient(), asset_client), host=args.host, port=args.port)
    return 0


def build_app(
    args: argparse.Namespace, client: DeadlockApiClient, live_client: LiveStreamClient, asset_client: AssetClient
) -> FastAPI:
    paths = DataPaths(args.data_dir) if args.data_dir else DataPaths()
    store = ModelStore(args.models_dir) if args.models_dir else ModelStore()
    return create_app(
        store,
        ReplaySource(client=client, paths=paths),
        live_client,
        assets=AssetCache(fetcher=asset_client, hero_source=client, paths=paths),
        names=PlayerNameCache(source=client, paths=paths),
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m predictlock.server")
    parser.add_argument("--data-dir", type=Path, help="data folder (default: the project's data/)")
    parser.add_argument("--models-dir", type=Path, help="models folder (default: the project's models/)")
    parser.add_argument("--host", default=DEFAULT_HOST, help=f"address to listen on (default: {DEFAULT_HOST})")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help=f"port to listen on (default: {DEFAULT_PORT})")
    return parser
