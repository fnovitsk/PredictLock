import argparse
import asyncio
from collections.abc import Sequence
from pathlib import Path

from predictlock.api_client import DeadlockApiClient
from predictlock.api_client.assets import AssetClient
from predictlock.api_client.live import LiveStreamClient
from predictlock.demo.export import export_demo
from predictlock.server.cli import build_app

DEFAULT_OUTPUT = Path(__file__).resolve().parents[4] / "frontend" / "demo"


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    with DeadlockApiClient() as client, AssetClient() as asset_client:
        app = build_app(args, client, LiveStreamClient(), asset_client)
        written = asyncio.run(export_demo(app, args.match_ids, args.output))
    print(f"Wrote {len(written)} files for {len(args.match_ids)} matches to {args.output}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m predictlock.demo")
    parser.add_argument("match_ids", type=int, nargs="+", help="finished matches to include")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT, help="folder for the demo's static files")
    parser.add_argument("--data-dir", type=Path, help="data folder (default: the project's data/)")
    parser.add_argument("--models-dir", type=Path, help="models folder (default: the project's models/)")
    return parser
