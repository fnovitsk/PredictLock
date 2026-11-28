import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Self

import pytest

from predictlock.api_client import MatchBatch, MatchQuery, PatchNote
from predictlock.ingest.cli import build_parser, main

FIXTURE = Path(__file__).parent / "fixtures" / "bulk_matches.json"
NOW = datetime(2026, 11, 21, 15, tzinfo=UTC)
BIG_DAYS = [datetime(2026, 11, 1, tzinfo=UTC)]


class FakeClient:
    def __init__(self) -> None:
        self._matches = [json.dumps(match).encode() for match in json.loads(FIXTURE.read_text(encoding="utf-8"))]
        self.queries: list[MatchQuery] = []

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc_info: object) -> None:
        pass

    def big_patch_days(self) -> list[datetime]:
        return BIG_DAYS

    def recent_patches(self) -> list[PatchNote]:
        return [PatchNote("Minor Update - 11-21-2026", datetime(2026, 11, 21, 1, tzinfo=UTC), "https://x")]

    def fetch_matches(self, query: MatchQuery) -> MatchBatch:
        self.queries.append(query)
        index = len(self.queries) - 1
        lines = self._matches[index : index + 1]
        return MatchBatch(lines=lines, read_compressed_bytes=1_000_000)

    def budget_spent_mb(self) -> float:
        return 2.7 * len(self.queries)


def run(tmp_path: Path, *args: str, client: FakeClient | None = None) -> int:
    return main(["--data-dir", str(tmp_path), *args], lambda: client or FakeClient(), lambda: NOW)


def test_download_stores_and_converts_matches(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    client = FakeClient()

    code = run(tmp_path, "download", "--target", "3", "--since", "2026-11-21", client=client)

    output = capsys.readouterr().out
    assert code == 0
    assert len(client.queries) == 3
    assert "Window: 2026-11-21 00:00 to 2026-11-21 03:00 UTC" in output
    assert "Minor Update - 11-21-2026" in output
    assert "[3/3]" in output
    assert "Stored 2 matches. Converted 2 slices to parquet." in output
    assert len(list((tmp_path / "parquet" / "matches").glob("*.parquet"))) == 2


def test_download_refuses_a_different_plan(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run(tmp_path, "download", "--target", "3", "--since", "2026-11-21")

    code = run(tmp_path, "download", "--target", "5", "--since", "2026-11-21")

    assert code == 2
    assert "target 3" in capsys.readouterr().err


def test_download_resumes_without_new_requests(tmp_path: Path) -> None:
    run(tmp_path, "download", "--target", "3", "--since", "2026-11-21")
    client = FakeClient()

    assert run(tmp_path, "download", "--target", "3", "--since", "2026-11-21", client=client) == 0
    assert client.queries == []


def test_status_reports_the_plan_and_tables(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run(tmp_path, "download", "--target", "3", "--since", "2026-11-21")
    capsys.readouterr()

    assert run(tmp_path, "status") == 0

    output = capsys.readouterr().out
    assert "Slices done: 3 of 3" in output
    assert "Matches stored: 2 of 3" in output
    assert "Budget used in total: 8 MB" in output
    assert "not yet converted: 0" in output
    assert "players: 24 rows" in output


def test_status_without_a_download(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(tmp_path, "status") == 0
    assert "No download has been planned" in capsys.readouterr().out


def test_reparse_rebuilds_from_raw(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run(tmp_path, "download", "--target", "3", "--since", "2026-11-21")
    capsys.readouterr()

    assert run(tmp_path, "reparse") == 0
    output = capsys.readouterr().out
    assert "Rebuilt parquet tables from 2 raw slices." in output
    assert "matches: 2 rows" in output


def test_since_is_read_as_a_utc_date() -> None:
    args = build_parser().parse_args(["download", "--since", "2026-10-30"])

    assert args.since == datetime(2026, 10, 30, tzinfo=UTC)
    assert args.target == 10_000
    assert args.slice_hours == 1.0


@pytest.mark.parametrize(
    "argv",
    [
        ["download", "--since", "30-10-2026"],
        ["download", "--target", "0"],
        ["download", "--slice-hours", "0"],
        [],
    ],
)
def test_rejects_bad_arguments(argv: list[str]) -> None:
    with pytest.raises(SystemExit):
        build_parser().parse_args(argv)
