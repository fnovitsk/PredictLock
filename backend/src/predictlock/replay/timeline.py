from dataclasses import dataclass
from datetime import datetime

import numpy as np
import pandas as pd

from predictlock.features.replay import LAST_HITS, replay_player_values, replay_states
from predictlock.features.state import TIME_COLUMN, objective_field
from predictlock.features.vector import features_from_state
from predictlock.model.train import WinModel
from predictlock.replay.source import ReplayMatch
from predictlock.swings import find_swings
from predictlock.teams import Team

GRID_STEP_S = 10
CONSUMED_FLAG = 1
UPGRADE_LEVEL_SHIFT = 16
PATRON = "Core"
PATRON_TIER = "patron"


@dataclass(frozen=True)
class TimelinePoint:
    time_s: int
    p_hidden_king_win: float


@dataclass(frozen=True)
class ObjectiveMarker:
    time_s: int
    objective: str
    tier: str | None
    destroyer_team: Team


@dataclass(frozen=True)
class MidBossMarker:
    time_s: int
    team_killed: Team | None
    team_claimed: Team | None


@dataclass(frozen=True)
class Player:
    slot: int
    team: Team
    hero_id: int
    kills: int
    deaths: int
    assists: int
    net_worth: int
    level: int
    name: str | None = None


@dataclass(frozen=True)
class Kill:
    time_s: int
    victim_slot: int
    killer_slot: int


@dataclass(frozen=True)
class ItemEvent:
    slot: int
    item_id: int
    time_s: int
    sold_s: int | None
    consumed: bool
    level: int


@dataclass(frozen=True)
class Swing:
    start_s: int
    end_s: int
    p_start: float
    p_end: float
    kills: dict[Team, int]
    objectives: list[ObjectiveMarker]
    mid_boss: list[MidBossMarker]


@dataclass(frozen=True)
class PlayerSeries:
    slot: int
    net_worth: list[int]
    kills: list[int]
    deaths: list[int]
    assists: list[int]
    level: list[int]
    player_damage: list[int]
    player_healing: list[int]
    last_hits: list[int]
    denies: list[int]
    objective_damage: list[int]


@dataclass(frozen=True)
class Timeline:
    match_id: int
    start_time: datetime
    duration_s: int
    winning_team: Team | None
    leaver_count: int
    model_version: str
    snapshot_times: list[int]
    players: list[Player]
    kills: list[Kill]
    series_times: list[int]
    player_series: list[PlayerSeries]
    item_events: list[ItemEvent]
    points: list[TimelinePoint]
    objectives: list[ObjectiveMarker]
    mid_boss: list[MidBossMarker]
    swings: list[Swing]


def build_timeline(replay: ReplayMatch, model: WinModel, model_version: str) -> Timeline:
    match = replay.match
    duration_s = int(match["duration_s"])
    states = replay_states(replay.tables, point_times(replay, duration_s))
    times = series_times(replay, duration_s)
    probabilities = model.predict_p_hidden_king_win(features_from_state(states))
    players = _players(replay.tables.players)
    kills = _kills(replay.tables.deaths)
    points = [
        TimelinePoint(time_s=int(time), p_hidden_king_win=float(p))
        for time, p in zip(states[TIME_COLUMN], probabilities, strict=True)
    ]
    objectives = _objective_markers(replay.tables.objectives)
    mid_boss = _mid_boss_markers(replay.tables.mid_boss)
    return Timeline(
        match_id=int(match["match_id"]),
        start_time=pd.Timestamp(match["start_time"]).to_pydatetime(),
        duration_s=duration_s,
        winning_team=_team_or_none(match["winning_team"]),
        leaver_count=int(match["leaver_count"]),
        model_version=model_version,
        snapshot_times=sorted(int(time) for time in replay.tables.player_stats["time_stamp_s"].unique()),
        players=players,
        kills=kills,
        series_times=times,
        player_series=[_player_series(replay, player.slot, times) for player in players],
        item_events=_item_events(replay.items),
        points=points,
        objectives=objectives,
        mid_boss=mid_boss,
        swings=match_swings(points, kills, players, objectives, mid_boss),
    )


def match_swings(
    points: list[TimelinePoint],
    kills: list[Kill],
    players: list[Player],
    objectives: list[ObjectiveMarker],
    mid_boss: list[MidBossMarker],
) -> list[Swing]:
    teams = {player.slot: player.team for player in players}
    return [
        Swing(
            start_s=window.start_s,
            end_s=window.end_s,
            p_start=window.p_start,
            p_end=window.p_end,
            kills={
                team: sum(1 for kill in kills if window.holds(kill) and teams.get(kill.killer_slot) is team)
                for team in Team
            },
            objectives=[marker for marker in objectives if window.holds(marker)],
            mid_boss=[marker for marker in mid_boss if window.holds(marker)],
        )
        for window in find_swings(points)
    ]


def point_times(replay: ReplayMatch, duration_s: int) -> list[int]:
    tables = replay.tables
    event_seconds = np.concatenate(
        [
            tables.deaths["game_time_s"].dropna().to_numpy(),
            tables.objectives["destroyed_time_s"].dropna().to_numpy(),
            tables.mid_boss["destroyed_time_s"].dropna().to_numpy(),
        ]
    ).astype("int64")
    times = np.concatenate([np.arange(0, duration_s + 1, GRID_STEP_S), [duration_s], event_seconds, event_seconds - 1])
    return np.unique(times[(times >= 0) & (times <= duration_s)]).tolist()


def series_times(replay: ReplayMatch, duration_s: int) -> list[int]:
    snapshots = replay.tables.player_stats["time_stamp_s"].to_numpy()
    times = np.concatenate([np.arange(0, duration_s, GRID_STEP_S), snapshots, [duration_s]])
    return np.unique(times[(times >= 0) & (times <= duration_s)]).astype(int).tolist()


def _player_series(replay: ReplayMatch, slot: int, times: list[int]) -> PlayerSeries:
    values = replay_player_values(replay.tables, slot, times)
    players = replay.tables.players
    final_last_hits = int(players.loc[players["player_slot"] == slot, "last_hits"].iloc[0])
    values[LAST_HITS] = _scaled_to_final(values[LAST_HITS], final_last_hits)
    return PlayerSeries(slot=slot, **{field: np.rint(column).astype(int).tolist() for field, column in values.items()})


def _scaled_to_final(values: np.ndarray, final: int) -> np.ndarray:
    last = values[-1] if len(values) else 0
    return values * (final / last) if last > 0 else values


def _players(players: pd.DataFrame) -> list[Player]:
    ordered = players.sort_values(["team", "player_slot"], key=_team_order, kind="stable")
    return [
        Player(
            slot=int(row.player_slot),
            team=Team(row.team),
            hero_id=int(row.hero_id),
            kills=int(row.kills),
            deaths=int(row.deaths),
            assists=int(row.assists),
            net_worth=int(row.net_worth),
            level=int(row.player_level),
        )
        for row in ordered.itertuples()
    ]


def _item_events(items: pd.DataFrame) -> list[ItemEvent]:
    ordered = items.sort_values(["game_time_s", "player_slot"], kind="stable")
    return [
        ItemEvent(
            slot=int(row.player_slot),
            item_id=int(row.item_id),
            time_s=int(row.game_time_s),
            sold_s=_sold_time(row.sold_time_s),
            consumed=row.flags == CONSUMED_FLAG,
            level=upgrade_level(int(row.upgrade_info) if pd.notna(row.upgrade_info) else 0),
        )
        for row in ordered.itertuples()
    ]


def _sold_time(value: object) -> int | None:
    return int(value) if isinstance(value, int | float) and pd.notna(value) and value > 0 else None


def upgrade_level(upgrade_info: int) -> int:
    return max(0, (upgrade_info >> UPGRADE_LEVEL_SHIFT).bit_count() - 1)


def _kills(deaths: pd.DataFrame) -> list[Kill]:
    by_heroes = deaths[deaths["by_enemy_hero"] & deaths["game_time_s"].notna()].sort_values(
        "game_time_s", kind="stable"
    )
    return [
        Kill(time_s=int(row.game_time_s), victim_slot=int(row.victim_slot), killer_slot=int(row.killer_slot))
        for row in by_heroes.itertuples()
    ]


def _team_order(column: pd.Series) -> pd.Series:
    return column.map(list(Team).index) if column.name == "team" else column


def _objective_markers(objectives: pd.DataFrame) -> list[ObjectiveMarker]:
    destroyed = objectives[objectives["destroyed_time_s"].notna() & objectives["destroyer_team"].notna()]
    return [
        ObjectiveMarker(
            time_s=int(row.destroyed_time_s),
            objective=row.objective,
            tier=_tier(row.objective),
            destroyer_team=Team(row.destroyer_team),
        )
        for row in destroyed.sort_values("destroyed_time_s", kind="stable").itertuples()
    ]


def _mid_boss_markers(mid_boss: pd.DataFrame) -> list[MidBossMarker]:
    killed = mid_boss[mid_boss["destroyed_time_s"].notna()]
    return [
        MidBossMarker(
            time_s=int(row.destroyed_time_s),
            team_killed=_team_or_none(row.team_killed),
            team_claimed=_team_or_none(row.team_claimed),
        )
        for row in killed.sort_values("destroyed_time_s", kind="stable").itertuples()
    ]


def _tier(objective: str) -> str | None:
    if objective == PATRON:
        return PATRON_TIER
    field = objective_field(objective)
    return field.value if field is not None else None


def _team_or_none(value: object) -> Team | None:
    return Team(value) if isinstance(value, str) else None
