import asyncio
from pathlib import Path
from typing import Any

import httpx
import pytest

from predictlock.api_client import ApiSettings
from predictlock.api_client.live import LiveQuery, LiveRow, LiveStreamClient
from predictlock.features.state import STATE_COLUMNS, StateField, state_column
from predictlock.features.vector import FEATURE_NAMES, features_from_state
from predictlock.live.clock import LiveClock
from predictlock.live.state import LiveStateBuilder
from predictlock.teams import Team

HK = Team.HIDDEN_KING
AM = Team.ARCHMOTHER
GAME_START_S = 50.0
START_TICK = int(GAME_START_S * 64)
FIXTURE_DIR = Path(__file__).parent / "fixtures" / "live_146254641"


def tick_at(second: float) -> int:
    return START_TICK + int(second * 64)


def row(query: LiveQuery, tick: int, **values: Any) -> LiveRow:
    return LiveRow(query=query, values={"tick": tick, **values})


def rules(tick: int, **values: Any) -> LiveRow:
    defaults = {"game_start": GAME_START_S, "paused_ticks": 0, "pause_start_tick": 0, "mid_boss_kills": 0}
    return row(LiveQuery.RULES, tick, **(defaults | values))


def player(tick: int, entity: int, team: Team | None, **values: Any) -> LiveRow:
    defaults = {"net_worth": 1000, "kills": 0, "level": 5, "alive": True}
    return row(LiveQuery.PLAYERS, tick, entity=entity, team=team, **(defaults | values))


def entity(
    tick: int, kind: str, number: int, team: Team, lane: int, life_state: int = 0, delta: str = "update"
) -> LiveRow:
    return row(
        LiveQuery.OBJECTIVES, tick, kind=kind, entity=number, team=team, lane=lane, life_state=life_state, delta=delta
    )


def team_row(tick: int, team: Team, bosses_alive: int) -> LiveRow:
    return row(LiveQuery.OBJECTIVES, tick, kind="team", entity=0, team=team, bosses_alive=bosses_alive, delta="create")


def event(tick: int, source: str, **values: Any) -> LiveRow:
    return row(LiveQuery.EVENTS, tick, source=source, **values)


def full_objectives(tick: int, standing_shrines: int = 2) -> list[LiveRow]:
    rows: list[LiveRow] = []
    number = 1000
    for team in Team:
        for kind, per_lane in [("guardian", 1), ("walker", 1), ("base_guardian", 2)]:
            for lane in (1, 4, 6):
                for _ in range(per_lane):
                    number += 1
                    rows.append(entity(tick, kind, number, team, lane, delta="create"))
        number += 1
        rows.append(entity(tick, "patron", number, team, 0, delta="create"))
        rows.append(team_row(tick, team, 13 + standing_shrines))
    return rows


def builder_with(*rows: LiveRow, second: float = 0) -> LiveStateBuilder:
    builder = LiveStateBuilder()
    for live_row in [rules(tick_at(second)), *full_objectives(tick_at(second)), *rows]:
        builder.add(live_row)
    return builder


def state_at(builder: LiveStateBuilder, second: int) -> dict[str, Any]:
    return builder.states([second]).iloc[0].to_dict()


def test_clock_converts_ticks_to_match_time() -> None:
    clock = LiveClock()
    clock.observe(START_TICK, GAME_START_S, 0, None)
    assert clock.match_time_s(tick_at(100)) == 100
    assert clock.match_second(tick_at(100.9)) == 100


def test_clock_stands_still_during_a_pause_and_resumes_after() -> None:
    clock = LiveClock()
    clock.observe(START_TICK, GAME_START_S, 0, None)
    pause_start = tick_at(200)
    clock.observe(pause_start - 1, GAME_START_S, 0, pause_start)
    clock.observe(pause_start + 640, GAME_START_S, 640, None)
    assert clock.match_time_s(pause_start + 320) == 200
    assert clock.match_time_s(pause_start + 640) == 200
    assert clock.match_time_s(pause_start + 640 + 64) == 201


def test_clock_ignores_rows_replayed_after_a_reconnect() -> None:
    clock = LiveClock()
    clock.observe(START_TICK, GAME_START_S, 0, None)
    clock.observe(tick_at(300), GAME_START_S, 640, None)
    clock.observe(tick_at(250), GAME_START_S, 0, None)
    assert clock.match_time_s(tick_at(310)) == 300


def test_not_ready_until_rules_players_and_objectives_arrive() -> None:
    builder = LiveStateBuilder()
    builder.add(player(tick_at(10), 1, HK))
    builder.add(player(tick_at(11), 1, HK))
    assert not builder.ready
    builder.add(rules(tick_at(10)))
    assert not builder.ready
    for live_row in full_objectives(tick_at(10)):
        builder.add(live_row)
    assert builder.ready


def test_player_totals_per_team_skip_non_players() -> None:
    builder = builder_with(
        player(tick_at(10), 1, HK, net_worth=1500, kills=2, level=7),
        player(tick_at(10), 2, HK, net_worth=500, alive=False),
        player(tick_at(10), 3, AM, net_worth=900, kills=1),
        player(tick_at(10), 13, None, net_worth=99999),
        player(tick_at(11), 1, HK, net_worth=1500, kills=2, level=7),
    )
    state = state_at(builder, 10)
    assert state[state_column(HK, StateField.NET_WORTH)] == 2000
    assert state[state_column(HK, StateField.KILLS)] == 2
    assert state[state_column(HK, StateField.LEVEL)] == 12
    assert state[state_column(HK, StateField.ALIVE)] == 1
    assert state[state_column(AM, StateField.NET_WORTH)] == 900


def test_state_uses_the_last_tick_within_the_second() -> None:
    builder = builder_with(
        player(tick_at(10), 1, HK, net_worth=1000),
        player(tick_at(10.9), 1, HK, net_worth=1100),
        player(tick_at(11.2), 1, HK, net_worth=1200),
        player(tick_at(12), 1, HK, net_worth=1300),
    )
    assert state_at(builder, 10)[state_column(HK, StateField.NET_WORTH)] == 1100
    assert state_at(builder, 11)[state_column(HK, StateField.NET_WORTH)] == 1200


def test_rows_replayed_after_a_reconnect_are_ignored() -> None:
    builder = builder_with(
        player(tick_at(20), 1, HK, net_worth=2000),
        player(tick_at(15), 1, HK, net_worth=1),
        player(tick_at(21), 1, HK, net_worth=2100),
        player(tick_at(22), 1, HK, net_worth=2200),
    )
    assert state_at(builder, 20)[state_column(HK, StateField.NET_WORTH)] == 2000
    assert state_at(builder, 21)[state_column(HK, StateField.NET_WORTH)] == 2100


def test_seconds_cover_the_closed_player_ticks() -> None:
    builder = builder_with(player(tick_at(10.5), 1, HK), player(tick_at(20.5), 1, HK), player(tick_at(30.5), 1, HK))
    assert (builder.first_second(), builder.latest_second()) == (11, 20)


def entity_numbers(kind: str, team: Team) -> list[int]:
    return [r.values["entity"] for r in full_objectives(0) if r.values["kind"] == kind and r.values["team"] is team]


def test_guardian_counts_for_the_destroyer_at_its_death_second() -> None:
    builder = builder_with(entity(tick_at(100), "guardian", entity_numbers("guardian", AM)[0], AM, 1, life_state=1))
    column = state_column(HK, StateField.GUARDIANS)
    assert state_at(builder, 99)[column] == 0
    assert state_at(builder, 100)[column] == 1
    assert state_at(builder, 100)[state_column(AM, StateField.GUARDIANS)] == 0


def test_delete_without_a_death_row_still_counts() -> None:
    builder = builder_with(entity(tick_at(100), "walker", entity_numbers("walker", HK)[0], HK, 1, delta="delete"))
    assert state_at(builder, 100)[state_column(AM, StateField.WALKERS)] == 1


def test_objectives_missing_at_connect_were_destroyed_before_it() -> None:
    builder = LiveStateBuilder()
    standing = [
        r for r in full_objectives(tick_at(600)) if not (r.values["kind"] == "guardian" and r.values["team"] is AM)
    ]
    for live_row in [rules(tick_at(600)), *standing]:
        builder.add(live_row)
    assert state_at(builder, 600)[state_column(HK, StateField.GUARDIANS)] == 3
    assert state_at(builder, 600)[state_column(AM, StateField.GUARDIANS)] == 0


def test_a_base_guardian_lane_counts_when_its_second_guardian_dies() -> None:
    first, second = entity_numbers("base_guardian", AM)[:2]
    builder = builder_with(
        entity(tick_at(1600), "base_guardian", first, AM, 1, life_state=1),
        entity(tick_at(1605), "base_guardian", second, AM, 1, life_state=1),
    )
    column = state_column(HK, StateField.BASE_GUARDIANS)
    assert state_at(builder, 1600)[column] == 0
    assert state_at(builder, 1605)[column] == 1


def test_a_lane_half_down_at_connect_completes_with_one_kill() -> None:
    builder = LiveStateBuilder()
    objectives = full_objectives(tick_at(1000))
    pair = [r for r in objectives if r.values["kind"] == "base_guardian" and r.values["team"] is AM][:2]
    for live_row in [rules(tick_at(1000)), *[r for r in objectives if r is not pair[0]]]:
        builder.add(live_row)
    column = state_column(HK, StateField.BASE_GUARDIANS)
    assert state_at(builder, 1000)[column] == 0
    builder.add(entity(tick_at(1100), "base_guardian", pair[1].values["entity"], AM, 1, life_state=1))
    assert state_at(builder, 1100)[column] == 1


def test_shrines_count_from_kill_events_after_connect() -> None:
    builder = builder_with(
        event(tick_at(2000), "boss_killed", team=AM, objective_class=28, mask_bit=10),
        event(tick_at(2000), "boss_killed", team=AM, objective_class=28, mask_bit=10),
        event(tick_at(2010), "boss_killed", team=AM, objective_class=28, mask_bit=11),
    )
    column = state_column(HK, StateField.SHRINES)
    assert [state_at(builder, second)[column] for second in (1999, 2000, 2010)] == [0, 1, 2]


def test_shrines_down_before_connect_come_from_bosses_alive() -> None:
    builder = LiveStateBuilder()
    for live_row in [rules(tick_at(1800)), *full_objectives(tick_at(1800), standing_shrines=1)]:
        builder.add(live_row)
    assert state_at(builder, 1800)[state_column(HK, StateField.SHRINES)] == 1


def test_patron_phase_one_counts_from_its_kill_event() -> None:
    builder = builder_with(event(tick_at(2100), "boss_killed", team=HK, objective_class=31, mask_bit=9))
    assert state_at(builder, 2100)[state_column(AM, StateField.PATRON_PHASE_1)] == 1


def test_mid_boss_claim_goes_to_the_first_pickup_after_the_kill() -> None:
    builder = builder_with(
        event(tick_at(1500), "boss_killed", team=None, objective_class=8),
        event(tick_at(1508), "rejuv_status", team=AM, rejuv_event=4, killer_team=HK),
        event(tick_at(1509), "rejuv_status", team=AM, rejuv_event=4, killer_team=HK),
    )
    assert state_at(builder, 1499)[state_column(AM, StateField.MID_BOSS_CLAIMS)] == 0
    assert state_at(builder, 1500)[state_column(AM, StateField.MID_BOSS_CLAIMS)] == 1
    assert state_at(builder, 1500)[state_column(HK, StateField.MID_BOSS_CLAIMS)] == 0
    marker = builder.mid_boss_markers()[0]
    assert (marker.time_s, marker.team_killed, marker.team_claimed) == (1500, HK, AM)


def test_mid_boss_before_connect_goes_to_the_buff_holder() -> None:
    builder = LiveStateBuilder()
    builder.add(rules(tick_at(1600), mid_boss_kills=2, hidden_king_rejuv_holders=3, archmother_rejuv_holders=0))
    for live_row in full_objectives(tick_at(1600)):
        builder.add(live_row)
    builder.add(player(tick_at(1600), 1, HK))
    builder.add(player(tick_at(1601), 1, HK))
    state = state_at(builder, 1600)
    assert state[state_column(HK, StateField.MID_BOSS_CLAIMS)] == 1
    assert state[state_column(AM, StateField.MID_BOSS_CLAIMS)] == 0
    assert builder.mid_boss_markers() == []


def test_no_buff_at_connect_leaves_earlier_claims_uncredited() -> None:
    builder = LiveStateBuilder()
    builder.add(rules(tick_at(1600), mid_boss_kills=1))
    assert state_at(builder, 1600)[state_column(HK, StateField.MID_BOSS_CLAIMS)] == 0


def test_mid_boss_kill_replayed_from_before_connect_is_not_counted_twice() -> None:
    builder = LiveStateBuilder()
    builder.add(rules(tick_at(1600), mid_boss_kills=1, archmother_rejuv_holders=2))
    builder.add(event(tick_at(1590), "boss_killed", team=None, objective_class=8))
    builder.add(event(tick_at(1595), "rejuv_status", team=AM, rejuv_event=4, killer_team=AM))
    assert state_at(builder, 1600)[state_column(AM, StateField.MID_BOSS_CLAIMS)] == 1


@pytest.mark.parametrize(
    ("objective_class", "mask_bit", "name", "tier"),
    [
        (5, 3, "Tier1Lane3", "guardians"),
        (29, 8, "Tier2Lane4", "walkers"),
        (28, 11, "TitanShieldGenerator2", "shrines"),
        (31, 9, "Titan", "patron_phase_1"),
    ],
)
def test_objective_markers_are_named_like_the_finished_data(
    objective_class: int, mask_bit: int, name: str, tier: str
) -> None:
    builder = builder_with(
        event(tick_at(900), "boss_killed", team=AM, objective_class=objective_class, mask_bit=mask_bit)
    )
    marker = builder.objective_markers()[0]
    assert (marker.time_s, marker.objective, marker.tier, marker.destroyer_team) == (900, name, tier, HK)


def test_a_base_guardian_marker_only_for_the_kill_that_clears_the_lane() -> None:
    pair = entity_numbers("base_guardian", HK)[:2]
    builder = builder_with(
        entity(tick_at(1600), "base_guardian", pair[0], HK, 1, life_state=1),
        event(tick_at(1600), "boss_killed", team=HK, objective_class=30, mask_bit=12),
        entity(tick_at(1610), "base_guardian", pair[1], HK, 1, life_state=1),
        event(tick_at(1610), "boss_killed", team=HK, objective_class=30, mask_bit=12),
    )
    markers = builder.objective_markers()
    assert [(m.time_s, m.objective, m.destroyer_team) for m in markers] == [(1610, "BarrackBossLane1", AM)]


def test_game_over_sets_the_winner_and_the_patron_marker() -> None:
    builder = builder_with(event(tick_at(2150), "game_over", team=AM))
    assert builder.ended
    assert builder.winning_team is AM
    assert builder.end_second() == 2150
    assert builder.objective_markers()[-1].objective == "Core"
    assert builder.objective_markers()[-1].destroyer_team is AM


def test_street_brawl_is_flagged_from_the_rules() -> None:
    builder = LiveStateBuilder()
    builder.add(rules(tick_at(10), street_brawl_state=2))
    assert builder.street_brawl


def fixture_builder() -> LiveStateBuilder:
    async def read(query: LiveQuery) -> list[LiveRow]:
        text = (FIXTURE_DIR / f"{query}.sse").read_text(encoding="utf-8")
        transport = httpx.MockTransport(lambda request: httpx.Response(200, content=text.encode()))
        async with LiveStreamClient(ApiSettings(), transport=transport) as client:
            return [item async for item in client.stream(146254641, query) if isinstance(item, LiveRow)]

    builder = LiveStateBuilder()
    for query in (LiveQuery.RULES, LiveQuery.OBJECTIVES, LiveQuery.EVENTS, LiveQuery.PLAYERS):
        for live_row in asyncio.run(read(query)):
            builder.add(live_row)
    return builder


def test_recorded_match_builds_states_the_model_can_use() -> None:
    builder = fixture_builder()
    assert builder.ready
    first, latest = builder.first_second(), builder.latest_second()
    assert first is not None and latest is not None
    states = builder.states(list(range(first, latest + 1)))
    assert list(states.columns) == list(STATE_COLUMNS)
    assert len(states) == latest - first + 1
    for team in Team:
        assert states[state_column(team, StateField.ALIVE)].between(0, 6).all()
        assert (states[state_column(team, StateField.NET_WORTH)] > 6 * 600).all()
        assert states[state_column(team, StateField.GUARDIANS)].between(0, 3).all()
    assert list(features_from_state(states).columns) == list(FEATURE_NAMES)


def test_recorded_match_counts_objectives_lost_before_the_connect() -> None:
    builder = fixture_builder()
    states = builder.states([builder.first_second() or 0])
    destroyed = sum(states[state_column(team, StateField.GUARDIANS)].iloc[0] for team in Team)
    assert destroyed > 0


def pawn(entity_index: int) -> int:
    return (7 << 14) | entity_index


def three_players(tick: int, **values: Any) -> list[LiveRow]:
    return [
        player(tick, 1, HK, pawn=pawn(41), hero_id=11, **values),
        player(tick, 2, AM, pawn=pawn(42), hero_id=12, **values),
        player(tick, 3, AM, pawn=pawn(43), hero_id=13, **values),
    ]


def test_players_list_hidden_king_first_with_their_latest_stats() -> None:
    builder = builder_with(
        player(tick_at(5), 4, AM, hero_id=7, kills=1, deaths=2, assists=3, net_worth=900, level=4),
        player(tick_at(5), 9, HK, hero_id=8, kills=5, deaths=0, assists=1, net_worth=2500, level=9),
        player(tick_at(6), 4, AM, hero_id=7, kills=2, deaths=2, assists=3, net_worth=1100, level=5),
    )
    assert [(p.slot, p.team, p.hero_id) for p in builder.players()] == [(9, HK, 8), (4, AM, 7)]
    assert builder.players()[1].kills == 2
    assert builder.players()[1].net_worth == 1100


def test_player_series_give_each_stat_as_of_each_time() -> None:
    builder = builder_with(
        player(tick_at(10), 1, HK, net_worth=1000, player_damage=0),
        player(tick_at(20), 1, HK, net_worth=2000, player_damage=300, player_healing=40),
        player(tick_at(30), 1, HK, net_worth=3000, player_damage=900, player_healing=40, deaths=1),
        player(tick_at(31), 1, HK, net_worth=3000, player_damage=900, player_healing=40, deaths=1),
    )
    [series] = builder.player_series([10, 19, 20, 30])
    assert series.slot == 1
    assert series.net_worth == [1000, 1000, 2000, 3000]
    assert series.player_damage == [0, 0, 300, 900]
    assert series.player_healing == [0, 0, 40, 40]
    assert series.deaths == [0, 0, 0, 1]


def test_player_series_track_last_hits_denies_and_objective_damage() -> None:
    builder = builder_with(
        player(tick_at(10), 1, HK, last_hits=3, denies=1, objective_damage=0),
        player(tick_at(20), 1, HK, last_hits=9, denies=2, objective_damage=1500),
        player(tick_at(21), 1, HK, last_hits=9, denies=2, objective_damage=1500),
    )
    [series] = builder.player_series([10, 20])
    assert series.last_hits == [3, 9]
    assert series.denies == [1, 2]
    assert series.objective_damage == [0, 1500]


@pytest.mark.parametrize(("raw", "expected"), [("SpeKtre", "SpeKtre"), ("  ", None), (None, None)])
def test_players_carry_their_live_names(raw: str | None, expected: str | None) -> None:
    builder = builder_with(player(tick_at(5), 1, HK, name=raw), player(tick_at(6), 1, HK, name=raw))
    [named] = builder.players()
    assert named.name == expected


def test_hero_kills_map_to_players_through_their_pawns() -> None:
    builder = builder_with(
        *three_players(tick_at(10)),
        event(tick_at(12), "hero_killed", team=AM, victim=42, attacker=41),
        *three_players(tick_at(13)),
    )
    [kill] = builder.kills()
    assert (kill.time_s, kill.victim_slot, kill.killer_slot) == (12, 2, 1)


def test_kills_by_teammates_or_non_heroes_are_left_out() -> None:
    builder = builder_with(
        *three_players(tick_at(10)),
        event(tick_at(12), "hero_killed", team=AM, victim=42, attacker=43),
        event(tick_at(14), "hero_killed", team=AM, victim=43, attacker=500),
        *three_players(tick_at(15)),
    )
    assert builder.kills() == []


def test_a_kill_seen_before_its_players_resolves_once_they_arrive() -> None:
    builder = builder_with(event(tick_at(12), "hero_killed", team=AM, victim=42, attacker=41))
    assert builder.kills() == []
    for live_row in [*three_players(tick_at(13)), *three_players(tick_at(14))]:
        builder.add(live_row)
    assert [(kill.victim_slot, kill.killer_slot) for kill in builder.kills()] == [(2, 1)]


def test_a_kill_replayed_after_a_reconnect_counts_once() -> None:
    kill = event(tick_at(12), "hero_killed", team=AM, victim=42, attacker=41)
    builder = builder_with(*three_players(tick_at(10)), kill, kill, *three_players(tick_at(13)))
    assert len(builder.kills()) == 1


def test_recorded_match_maps_every_hero_kill_to_opposing_players() -> None:
    builder = fixture_builder()
    teams = {p.slot: p.team for p in builder.players()}
    kills = builder.kills()
    assert len(kills) == 6
    assert all(teams[kill.victim_slot] != teams[kill.killer_slot] for kill in kills)
    assert [kill.time_s for kill in kills] == sorted(kill.time_s for kill in kills)
    assert len(builder.players()) == 12
