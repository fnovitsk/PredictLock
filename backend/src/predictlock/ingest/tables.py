import gzip
import json
import os
import shutil
from pathlib import Path

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from predictlock.ingest.parse import parse_matches
from predictlock.ingest.paths import DataPaths
from predictlock.ingest.schemas import TABLES

RAW_SUFFIX = ".ndjson.gz"


def parse_raw_file(path: Path) -> dict[str, pa.Table]:
    with gzip.open(path, "rb") as handle:
        return parse_matches(json.loads(line) for line in handle if line.strip())


def convert_slice(paths: DataPaths, slice_key: str) -> None:
    for name, table in parse_raw_file(paths.raw_file(slice_key)).items():
        _write_table(table, paths.parquet_dir / name / f"{slice_key}.parquet")


def raw_slice_keys(paths: DataPaths) -> list[str]:
    if not paths.raw_dir.exists():
        return []
    return sorted(path.name.removesuffix(RAW_SUFFIX) for path in paths.raw_dir.glob(f"*{RAW_SUFFIX}"))


def unconverted_slice_keys(paths: DataPaths) -> list[str]:
    return [key for key in raw_slice_keys(paths) if not _is_converted(paths, key)]


def convert_missing(paths: DataPaths) -> list[str]:
    keys = unconverted_slice_keys(paths)
    for key in keys:
        convert_slice(paths, key)
    return keys


def reparse(paths: DataPaths) -> list[str]:
    if paths.parquet_dir.exists():
        shutil.rmtree(paths.parquet_dir)
    return convert_missing(paths)


def read_table(paths: DataPaths, name: str) -> pd.DataFrame:
    folder = paths.parquet_dir / name
    if not folder.exists():
        return TABLES[name].empty_table().to_pandas()
    return pq.read_table(folder, schema=TABLES[name]).to_pandas()


def table_row_counts(paths: DataPaths) -> dict[str, int]:
    return {
        name: sum(pq.read_metadata(path).num_rows for path in (paths.parquet_dir / name).glob("*.parquet"))
        for name in TABLES
    }


def _is_converted(paths: DataPaths, slice_key: str) -> bool:
    return all((paths.parquet_dir / name / f"{slice_key}.parquet").exists() for name in TABLES)


def _write_table(table: pa.Table, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp")
    pq.write_table(table, temporary)
    os.replace(temporary, path)
