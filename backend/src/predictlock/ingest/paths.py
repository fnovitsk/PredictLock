from dataclasses import dataclass
from pathlib import Path

DEFAULT_DATA_ROOT = Path(__file__).resolve().parents[4] / "data"


@dataclass(frozen=True)
class DataPaths:
    root: Path = DEFAULT_DATA_ROOT

    @property
    def raw_dir(self) -> Path:
        return self.root / "raw"

    @property
    def parquet_dir(self) -> Path:
        return self.root / "parquet"

    @property
    def state_file(self) -> Path:
        return self.root / "ingest" / "state.json"

    def raw_file(self, slice_key: str) -> Path:
        return self.raw_dir / f"{slice_key}.ndjson.gz"
