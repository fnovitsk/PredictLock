import gzip
import json
import os
from pathlib import Path

import pandas as pd
import pytest

from predictlock.features.dataset import (
    DATASET_COLUMNS,
    LABEL,
    WEIGHT,
    dataset_file,
    dataset_from_tables,
    eligible_matches,
    load_bulk_tables,
    load_dataset,
)
from predictlock.ingest.paths import DataPaths
from predictlock.ingest.tables import convert_missing, read_table

FIXTURE = Path(__file__).parent / "fixtures" / "bulk_matches.json"
HIDDEN_KING_WIN = 143783796
ARCHMOTHER_WIN_WITH_LEAVERS = 143787450


@pytest.fixture
def paths(tmp_path: Path) -> DataPaths:
    paths = DataPaths(tmp_path)
    for index, match in enumerate(json.loads(FIXTURE.read_text(encoding="utf-8"))):
        path = paths.raw_file(f"2026112{index}T000000Z")
        path.parent.mkdir(parents=True, exist_ok=True)
        with gzip.open(path, "wb") as handle:
            handle.write(json.dumps(match).encode() + b"\n")
    convert_missing(paths)
    return paths


@pytest.fixture
def dataset(paths: DataPaths) -> pd.DataFrame:
    return dataset_from_tables(load_bulk_tables(paths), read_table(paths, "matches"))


def match(match_id: int, **overrides: object) -> dict[str, object]:
    return {
        "match_id": match_id,
        "duration_s": 1800,
        "winning_team": "hidden_king",
        "not_scored": False,
        "leaver_count": 0,
        **overrides,
    }


def full_teams(*match_ids: int) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {"match_id": match_id, "player_slot": slot, "team": "hidden_king" if slot <= 6 else "archmother"}
            for match_id in match_ids
            for slot in range(1, 13)
        ]
    )


def test_exclusions() -> None:
    matches = pd.DataFrame(
        [
            match(1),
            match(2, duration_s=299),
            match(3, winning_team=None),
            match(4, not_scored=True),
            match(5, leaver_count=1),
            match(6),
            match(7, not_scored=None),
        ]
    )
    players = full_teams(1, 2, 3, 4, 5, 7)
    short_handed = full_teams(6)
    players = pd.concat([players, short_handed[short_handed.player_slot != 12]])

    assert eligible_matches(matches, players)["match_id"].tolist() == [1, 7]


def test_leaver_match_is_dropped(dataset: pd.DataFrame) -> None:
    assert ARCHMOTHER_WIN_WITH_LEAVERS not in set(dataset["match_id"])


def test_final_snapshot_is_dropped(dataset: pd.DataFrame) -> None:
    assert dataset["time_s"].tolist() == [180, 360]


def test_label_and_equal_match_weight(dataset: pd.DataFrame) -> None:
    assert list(dataset.columns) == DATASET_COLUMNS
    assert dataset[LABEL].tolist() == [True, True]
    assert dataset[WEIGHT].tolist() == [0.5, 0.5]
    assert dataset.groupby("match_id")[WEIGHT].sum().tolist() == [1.0]


def test_load_dataset_writes_then_reuses_the_cache(paths: DataPaths) -> None:
    first = load_dataset(paths)
    written = dataset_file(paths).stat().st_mtime_ns

    second = load_dataset(paths)

    assert dataset_file(paths).stat().st_mtime_ns == written
    pd.testing.assert_frame_equal(first, second)


def test_newer_tables_rebuild_the_cache(paths: DataPaths) -> None:
    load_dataset(paths)
    cache = dataset_file(paths)
    old = cache.stat().st_mtime - 60
    os.utime(cache, (old, old))

    load_dataset(paths)

    assert cache.stat().st_mtime > old


def test_refresh_rebuilds_the_cache(paths: DataPaths) -> None:
    load_dataset(paths)
    cache = dataset_file(paths)
    old = cache.stat().st_mtime - 60
    os.utime(cache, (old, old))
    for table in paths.parquet_dir.glob("*/*.parquet"):
        os.utime(table, (old - 60, old - 60))

    load_dataset(paths)
    assert cache.stat().st_mtime == old

    load_dataset(paths, refresh=True)
    assert cache.stat().st_mtime > old
