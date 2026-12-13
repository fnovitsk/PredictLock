import json
from collections.abc import Callable
from datetime import UTC, datetime

import httpx
import pytest

from predictlock.api_client import (
    ApiRequestError,
    ApiSettings,
    DeadlockApiClient,
    MatchQuery,
    ReadBudget,
)

Handler = Callable[[httpx.Request], httpx.Response]
QUERY = MatchQuery(
    started_from=datetime(2026, 11, 20, 12, tzinfo=UTC),
    started_before=datetime(2026, 11, 20, 13, tzinfo=UTC),
    limit=7,
)


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0
        self.sleeps: list[float] = []

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


def make_client(handler: Handler, clock: FakeClock | None = None, **settings: str) -> DeadlockApiClient:
    clock = clock or FakeClock()
    return DeadlockApiClient(
        settings=ApiSettings(**settings),
        budget=ReadBudget(clock=clock, sleep=clock.sleep),
        transport=httpx.MockTransport(handler),
        sleep=clock.sleep,
    )


def ndjson_response(matches: list[dict[str, int]], read_bytes: int = 5_000_000) -> httpx.Response:
    body = "".join(json.dumps(match) + "\n" for match in matches)
    return httpx.Response(200, content=body.encode(), headers={"X-CH-Read-Compressed-Bytes": str(read_bytes)})


def test_sends_explicit_user_agent() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=[])

    make_client(handler).big_patch_days()

    assert seen[0].headers["User-Agent"] == "predictlock-client/0.1"
    assert "X-API-KEY" not in seen[0].headers


def test_sends_api_key_when_configured() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=[])

    make_client(handler, api_key="secret").big_patch_days()

    assert seen[0].headers["X-API-KEY"] == "secret"


def test_match_query_filters_to_standard_matches_in_the_slice() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return ndjson_response([])

    make_client(handler).fetch_matches(QUERY)

    params = seen[0].url.params
    assert seen[0].url.path == "/v1/matches/metadata"
    assert params["game_mode"] == "normal"
    assert params["match_mode"] == "ranked,unranked"
    assert params["min_unix_timestamp"] == str(int(QUERY.started_from.timestamp()))
    assert params["max_unix_timestamp"] == str(int(QUERY.started_before.timestamp()))
    assert params["limit"] == "7"
    assert params["format"] == "ndjson"
    assert params["include_more_info"] == "true"
    assert params["include_player_stats"] == "true"
    assert params["include_player_death_details"] == "true"


def test_fetch_matches_returns_raw_lines_unchanged() -> None:
    raw = b'{"match_id": 1, "x": "\\u00e9"}\n\n{"match_id": 2}\n'

    batch = make_client(lambda _: httpx.Response(200, content=raw)).fetch_matches(QUERY)

    assert batch.lines == [b'{"match_id": 1, "x": "\\u00e9"}', b'{"match_id": 2}']


def test_fetch_matches_charges_the_read_cost() -> None:
    client = make_client(lambda _: ndjson_response([{"match_id": 1}], read_bytes=10_000_000))

    batch = client.fetch_matches(QUERY)

    assert batch.read_compressed_bytes == 10_000_000
    assert client.budget_spent_mb() == pytest.approx(27.0)


def not_found_response(read_bytes: int = 3_000_000) -> httpx.Response:
    return httpx.Response(
        404,
        json={"status": 404, "error": "No matches found"},
        headers={"X-CH-Read-Compressed-Bytes": str(read_bytes)},
    )


def test_fetch_match_asks_for_one_standard_match_by_id() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return ndjson_response([{"match_id": 143507762}])

    make_client(handler).fetch_match(143507762)

    params = seen[0].url.params
    assert seen[0].url.path == "/v1/matches/metadata"
    assert params["match_ids"] == "143507762"
    assert params["limit"] == "1"
    assert params["game_mode"] == "normal"
    assert params["match_mode"] == "ranked,unranked"
    assert params["format"] == "ndjson"
    assert params["include_player_stats"] == "true"
    assert params["include_player_death_details"] == "true"
    assert "min_unix_timestamp" not in params


def test_fetch_match_returns_the_raw_line() -> None:
    raw = b'{"match_id": 143507762, "x": "\\u00e9"}\n'

    line = make_client(lambda _: httpx.Response(200, content=raw)).fetch_match(143507762)

    assert line == b'{"match_id": 143507762, "x": "\\u00e9"}'


def test_fetch_match_returns_none_when_the_api_has_no_such_match() -> None:
    clock = FakeClock()

    line = make_client(lambda _: not_found_response(), clock).fetch_match(146189911)

    assert line is None
    assert clock.sleeps == []


def test_fetch_match_charges_the_read_cost_of_a_miss() -> None:
    client = make_client(lambda _: not_found_response(read_bytes=10_000_000))

    client.fetch_match(146189911)

    assert client.budget_spent_mb() == pytest.approx(27.0)


def test_fetch_matches_still_raises_on_404() -> None:
    with pytest.raises(ApiRequestError) as error:
        make_client(lambda _: not_found_response()).fetch_matches(QUERY)

    assert error.value.status_code == 404


def test_match_game_mode_asks_for_info_only_in_any_game_mode() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, content=b'{"match_id": 145555897, "game_mode": "StreetBrawl"}\n')

    mode = make_client(handler).match_game_mode(145555897)

    params = seen[0].url.params
    assert mode == "StreetBrawl"
    assert params["match_ids"] == "145555897"
    assert params["include_info"] == "true"
    assert "game_mode" not in params
    assert "include_player_stats" not in params


def test_match_game_mode_returns_none_when_the_api_has_no_such_match() -> None:
    assert make_client(lambda _: not_found_response()).match_game_mode(146189911) is None


def test_retries_after_429_using_retry_after() -> None:
    clock = FakeClock()
    responses = iter([httpx.Response(429, headers={"Retry-After": "3"}), ndjson_response([{"match_id": 1}])])

    batch = make_client(lambda _: next(responses), clock).fetch_matches(QUERY)

    assert clock.sleeps == [3.0]
    assert batch.lines == [b'{"match_id": 1}']


def test_retries_server_errors_with_backoff() -> None:
    clock = FakeClock()
    responses = iter([httpx.Response(502), httpx.Response(503), httpx.Response(200, json=[])])

    make_client(lambda _: next(responses), clock).big_patch_days()

    assert clock.sleeps == [2.0, 4.0]


def test_retries_transport_errors() -> None:
    clock = FakeClock()
    calls = iter([httpx.ConnectError("down"), httpx.Response(200, json=[])])

    def handler(_: httpx.Request) -> httpx.Response:
        outcome = next(calls)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    make_client(handler, clock).big_patch_days()

    assert clock.sleeps == [2.0]


def test_does_not_retry_client_errors() -> None:
    clock = FakeClock()

    with pytest.raises(ApiRequestError) as error:
        make_client(lambda _: httpx.Response(403, text="forbidden"), clock).big_patch_days()

    assert error.value.status_code == 403
    assert clock.sleeps == []


def test_gives_up_after_max_attempts() -> None:
    clock = FakeClock()

    with pytest.raises(ApiRequestError):
        make_client(lambda _: httpx.Response(429, headers={"Retry-After": "1"}), clock).big_patch_days()

    assert clock.sleeps == [1.0] * 5


def test_big_patch_days_are_sorted_datetimes() -> None:
    days = ["2026-09-29T20:25:11Z", "2026-05-22T21:51:02Z"]

    result = make_client(lambda _: httpx.Response(200, json=days)).big_patch_days()

    assert result == [datetime(2026, 5, 22, 21, 51, 2, tzinfo=UTC), datetime(2026, 9, 29, 20, 25, 11, tzinfo=UTC)]


def test_recent_patches_strip_titles() -> None:
    notes = [{"title": " Minor Update - 11-26-2026", "pub_date": "2026-11-26T17:21:48Z", "link": "https://x"}]

    [note] = make_client(lambda _: httpx.Response(200, json=notes)).recent_patches()

    assert note.title == "Minor Update - 11-26-2026"
    assert note.published_at == datetime(2026, 11, 26, 17, 21, 48, tzinfo=UTC)
    assert note.link == "https://x"


def test_settings_read_key_and_base_url_from_env() -> None:
    settings = ApiSettings.from_env({"DEADLOCK_API_KEY": "k", "DEADLOCK_API_BASE_URL": "http://local"})

    assert settings.api_key == "k"
    assert settings.base_url == "http://local"


def test_settings_treat_empty_key_as_missing() -> None:
    assert ApiSettings.from_env({"DEADLOCK_API_KEY": ""}).api_key is None


def test_steam_names_asks_for_all_accounts_at_once_and_skips_blank_names() -> None:
    requests: list[httpx.Request] = []
    profiles = [{"account_id": 7, "personaname": "Seven"}, {"account_id": 9, "personaname": ""}]

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json=profiles)

    names = make_client(handler).steam_names([7, 9])

    assert names == {7: "Seven"}
    assert requests[0].url.path == "/v1/players/steam"
    assert requests[0].url.params["account_ids"] == "7,9"


def test_steam_names_without_accounts_asks_nothing() -> None:
    assert make_client(lambda _: pytest.fail("no request expected")).steam_names([]) == {}
