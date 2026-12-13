import gzip
import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

import pandas as pd

from predictlock.features.bulk import BulkTables
from predictlock.ingest.parse import parse_matches
from predictlock.ingest.paths import DataPaths

STANDARD_GAME_MODE = "Normal"
CACHE_SUFFIX = ".ndjson.gz"


class MatchClient(Protocol):
    def fetch_match(self, match_id: int) -> bytes | None: ...

    def match_game_mode(self, match_id: int) -> str | None: ...


class MatchNotAvailableError(Exception):
    def __init__(self, match_id: int) -> None:
        super().__init__(f"match {match_id} is not available from deadlock-api yet")
        self.match_id = match_id


class NotStandardMatchError(Exception):
    def __init__(self, match_id: int, game_mode: str) -> None:
        super().__init__(f"match {match_id} is a {game_mode} match, not a standard 6v6 match")
        self.match_id = match_id
        self.game_mode = game_mode


@dataclass(frozen=True)
class ReplayMatch:
    match: pd.Series
    tables: BulkTables
    items: pd.DataFrame
    accounts: dict[int, int]


@dataclass(frozen=True)
class ReplaySource:
    client: MatchClient
    paths: DataPaths = field(default_factory=DataPaths)

    @property
    def cache_dir(self) -> Path:
        return self.paths.root / "replay"

    def cache_file(self, match_id: int) -> Path:
        return self.cache_dir / f"{match_id}{CACHE_SUFFIX}"

    def load(self, match_id: int) -> ReplayMatch:
        return replay_match(json.loads(self._cached_line(match_id) or self._download(match_id)))

    def _cached_line(self, match_id: int) -> bytes | None:
        path = self.cache_file(match_id)
        if not path.exists():
            return None
        with gzip.open(path, "rb") as handle:
            return handle.read()

    def _download(self, match_id: int) -> bytes:
        line = self.client.fetch_match(match_id)
        if line is None:
            raise self._missing_match_error(match_id)
        self._write_cache(match_id, line)
        return line

    def _missing_match_error(self, match_id: int) -> Exception:
        game_mode = self.client.match_game_mode(match_id)
        if game_mode is not None and game_mode != STANDARD_GAME_MODE:
            return NotStandardMatchError(match_id, game_mode)
        return MatchNotAvailableError(match_id)

    def _write_cache(self, match_id: int, line: bytes) -> None:
        path = self.cache_file(match_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(f".{path.name}.tmp")
        with gzip.open(temporary, "wb") as handle:
            handle.write(line)
        os.replace(temporary, path)


def replay_match(match: dict[str, Any]) -> ReplayMatch:
    tables = {name: table.to_pandas() for name, table in parse_matches([match]).items()}
    return ReplayMatch(
        match=tables["matches"].iloc[0],
        tables=BulkTables(
            players=tables["players"],
            player_stats=tables["player_stats"],
            deaths=tables["deaths"],
            objectives=tables["objectives"],
            mid_boss=tables["mid_boss"],
        ),
        items=tables["items"],
        accounts={
            player["player_slot"]: player["account_id"] for player in match["players"] if player.get("account_id")
        },
    )
