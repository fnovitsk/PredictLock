import json
import os
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from predictlock.ingest.paths import DataPaths


class ProfileSource(Protocol):
    def steam_names(self, account_ids: list[int]) -> dict[int, str]: ...


@dataclass(frozen=True)
class PlayerNameCache:
    source: ProfileSource
    paths: DataPaths = field(default_factory=DataPaths)
    _lock: threading.Lock = field(default_factory=threading.Lock, compare=False, repr=False)

    def names_file(self, match_id: int) -> Path:
        return self.paths.root / "assets" / "players" / f"{match_id}.json"

    def names(self, match_id: int, accounts: dict[int, int]) -> dict[int, str]:
        with self._lock:
            path = self.names_file(match_id)
            if path.exists():
                return {int(slot): name for slot, name in json.loads(path.read_text(encoding="utf-8")).items()}
            by_account = self.source.steam_names(sorted(set(accounts.values())))
            names = {slot: by_account[account] for slot, account in accounts.items() if account in by_account}
            _write_json(path, {str(slot): name for slot, name in names.items()})
            return names


def _write_json(path: Path, content: dict[str, str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp")
    temporary.write_text(json.dumps(content, ensure_ascii=False), encoding="utf-8")
    os.replace(temporary, path)
