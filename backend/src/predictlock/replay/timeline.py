from dataclasses import dataclass
from datetime import datetime

import numpy as np
import pandas as pd

from predictlock.features.replay import replay_states
from predictlock.features.state import TIME_COLUMN, objective_field
from predictlock.features.vector import features_from_state
from predictlock.model.train import WinModel
from predictlock.replay.source import ReplayMatch
from predictlock.teams import Team

GRID_STEP_S = 10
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
class Timeline:
    match_id: int
    start_time: datetime
    duration_s: int
    winning_team: Team | None
    leaver_count: int
    model_version: str
    snapshot_times: list[int]
    points: list[TimelinePoint]
    objectives: list[ObjectiveMarker]
    mid_boss: list[MidBossMarker]


def build_timeline(replay: ReplayMatch, model: WinModel, model_version: str) -> Timeline:
    match = replay.match
    duration_s = int(match["duration_s"])
    states = replay_states(replay.tables, point_times(replay, duration_s))
    probabilities = model.predict_p_hidden_king_win(features_from_state(states))
    return Timeline(
        match_id=int(match["match_id"]),
        start_time=pd.Timestamp(match["start_time"]).to_pydatetime(),
        duration_s=duration_s,
        winning_team=_team_or_none(match["winning_team"]),
        leaver_count=int(match["leaver_count"]),
        model_version=model_version,
        snapshot_times=sorted(int(time) for time in replay.tables.player_stats["time_stamp_s"].unique()),
        points=[
            TimelinePoint(time_s=int(time), p_hidden_king_win=float(p))
            for time, p in zip(states[TIME_COLUMN], probabilities, strict=True)
        ],
        objectives=_objective_markers(replay.tables.objectives),
        mid_boss=_mid_boss_markers(replay.tables.mid_boss),
    )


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
