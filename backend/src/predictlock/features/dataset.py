import os
from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq

from predictlock.features.bulk import BulkTables, bulk_states
from predictlock.features.state import STATE_COLUMNS, TIME_COLUMN
from predictlock.ingest.paths import DataPaths
from predictlock.ingest.tables import read_table
from predictlock.teams import Team

MIN_DURATION_S = 300
TEAM_SIZE = 6
LABEL = "hidden_king_won"
WEIGHT = "weight"
DATASET_COLUMNS = ["match_id", "start_time", *STATE_COLUMNS, LABEL, WEIGHT]


def eligible_matches(matches: pd.DataFrame, players: pd.DataFrame) -> pd.DataFrame:
    keep = (
        (matches["duration_s"] >= MIN_DURATION_S)
        & matches["winning_team"].notna()
        & ~matches["not_scored"].fillna(False).astype(bool)
        & (matches["leaver_count"] == 0)
        & matches["match_id"].isin(_full_team_match_ids(players))
    )
    return matches[keep]


def dataset_from_tables(tables: BulkTables, matches: pd.DataFrame) -> pd.DataFrame:
    eligible = eligible_matches(matches, tables.players)[["match_id", "start_time", "duration_s", "winning_team"]]
    rows = bulk_states(tables).merge(eligible, on="match_id")
    rows = rows[rows[TIME_COLUMN] < rows["duration_s"]].copy()
    rows[LABEL] = rows["winning_team"] == Team.HIDDEN_KING.value
    rows[WEIGHT] = 1.0 / rows.groupby("match_id")["match_id"].transform("size")
    return rows[DATASET_COLUMNS].sort_values(["match_id", TIME_COLUMN]).reset_index(drop=True)


def dataset_file(paths: DataPaths) -> Path:
    return paths.root / "features" / "snapshots.parquet"


def load_dataset(paths: DataPaths, refresh: bool = False) -> pd.DataFrame:
    if not refresh and _is_fresh(paths):
        return pd.read_parquet(dataset_file(paths))
    return build_dataset(paths)


def build_dataset(paths: DataPaths) -> pd.DataFrame:
    dataset = dataset_from_tables(load_bulk_tables(paths), read_table(paths, "matches"))
    _write_dataset(dataset, dataset_file(paths))
    return pd.read_parquet(dataset_file(paths))


def load_bulk_tables(paths: DataPaths) -> BulkTables:
    return BulkTables(
        players=read_table(paths, "players"),
        player_stats=read_table(paths, "player_stats"),
        deaths=read_table(paths, "deaths"),
        objectives=read_table(paths, "objectives"),
        mid_boss=read_table(paths, "mid_boss"),
    )


def _full_team_match_ids(players: pd.DataFrame) -> pd.Index:
    sizes = players.groupby(["match_id", "team"]).size().unstack("team")
    sizes = sizes.reindex(columns=list(Team), fill_value=0).fillna(0)
    return sizes.index[(sizes == TEAM_SIZE).all(axis=1)]


def _is_fresh(paths: DataPaths) -> bool:
    path = dataset_file(paths)
    if not path.exists() or path.stat().st_mtime < _newest_table_time(paths):
        return False
    return pq.read_schema(path).names == DATASET_COLUMNS


def _newest_table_time(paths: DataPaths) -> float:
    return max((table.stat().st_mtime for table in paths.parquet_dir.glob("*/*.parquet")), default=0.0)


def _write_dataset(dataset: pd.DataFrame, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp")
    dataset.to_parquet(temporary, index=False)
    os.replace(temporary, path)
