import gzip
import json
from pathlib import Path

import pytest

from predictlock.ingest.paths import DataPaths
from predictlock.ingest.schemas import TABLES
from predictlock.ingest.tables import (
    convert_missing,
    convert_slice,
    raw_slice_keys,
    read_table,
    reparse,
    unconverted_slice_keys,
)

FIXTURE = Path(__file__).parent / "fixtures" / "bulk_matches.json"


@pytest.fixture
def paths(tmp_path: Path) -> DataPaths:
    paths = DataPaths(tmp_path)
    for index, match in enumerate(json.loads(FIXTURE.read_text(encoding="utf-8"))):
        path = paths.raw_file(f"2026112{index}T000000Z")
        path.parent.mkdir(parents=True, exist_ok=True)
        with gzip.open(path, "wb") as handle:
            handle.write(json.dumps(match).encode() + b"\n")
    return paths


def test_lists_raw_slice_keys(paths: DataPaths) -> None:
    assert raw_slice_keys(paths) == ["20261120T000000Z", "20261121T000000Z"]


def test_convert_slice_writes_one_file_per_table(paths: DataPaths) -> None:
    convert_slice(paths, "20261120T000000Z")

    for name in TABLES:
        assert (paths.parquet_dir / name / "20261120T000000Z.parquet").exists()
    assert unconverted_slice_keys(paths) == ["20261121T000000Z"]


def test_convert_missing_only_converts_new_slices(paths: DataPaths) -> None:
    convert_slice(paths, "20261120T000000Z")

    assert convert_missing(paths) == ["20261121T000000Z"]
    assert convert_missing(paths) == []


def test_read_table_combines_slices_with_the_schema(paths: DataPaths) -> None:
    convert_missing(paths)

    matches = read_table(paths, "matches")
    players = read_table(paths, "players")

    assert sorted(matches["match_id"]) == [143783796, 143787450]
    assert list(matches.columns) == TABLES["matches"].names
    assert len(players) == 24


def test_read_table_is_empty_before_any_conversion(tmp_path: Path) -> None:
    table = read_table(DataPaths(tmp_path), "deaths")

    assert table.empty
    assert list(table.columns) == TABLES["deaths"].names


def test_reparse_rebuilds_identical_tables(paths: DataPaths) -> None:
    convert_missing(paths)
    before = {name: read_table(paths, name) for name in TABLES}
    stale = paths.parquet_dir / "matches" / "20261099T000000Z.parquet"
    stale.write_bytes(b"not parquet")

    assert reparse(paths) == ["20261120T000000Z", "20261121T000000Z"]

    assert not stale.exists()
    for name, table in before.items():
        assert read_table(paths, name).equals(table)
