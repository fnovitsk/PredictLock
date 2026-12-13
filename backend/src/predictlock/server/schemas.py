from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict

from predictlock.api_client.assets import ItemKind
from predictlock.live.session import LiveStatus
from predictlock.teams import Team


class Schema(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class TimelinePointOut(Schema):
    time_s: int
    p_hidden_king_win: float


class ObjectiveMarkerOut(Schema):
    time_s: int
    objective: str
    tier: str | None
    destroyer_team: Team


class MidBossMarkerOut(Schema):
    time_s: int
    team_killed: Team | None
    team_claimed: Team | None


class PlayerOut(Schema):
    slot: int
    team: Team
    hero_id: int
    kills: int
    deaths: int
    assists: int
    net_worth: int
    level: int
    name: str | None = None


class PlayerNameOut(Schema):
    slot: int
    name: str


class KillOut(Schema):
    time_s: int
    victim_slot: int
    killer_slot: int


class SwingOut(Schema):
    start_s: int
    end_s: int
    p_start: float
    p_end: float
    kills: dict[Team, int]
    objectives: list[ObjectiveMarkerOut]
    mid_boss: list[MidBossMarkerOut]


class PlayerSeriesOut(Schema):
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


class HeroOut(Schema):
    id: int
    name: str
    color: str | None
    abilities: list[int]


class ItemOut(Schema):
    id: int
    name: str
    kind: ItemKind
    slot: str | None
    tier: int | None
    cost: int | None


class ItemEventOut(Schema):
    slot: int
    item_id: int
    time_s: int
    sold_s: int | None
    consumed: bool
    level: int


class TimelineOut(Schema):
    match_id: int
    start_time: datetime
    duration_s: int
    winning_team: Team | None
    leaver_count: int
    model_version: str
    snapshot_times: list[int]
    players: list[PlayerOut]
    kills: list[KillOut]
    series_times: list[int]
    player_series: list[PlayerSeriesOut]
    item_events: list[ItemEventOut]
    points: list[TimelinePointOut]
    objectives: list[ObjectiveMarkerOut]
    mid_boss: list[MidBossMarkerOut]
    swings: list[SwingOut]


class ScoresOut(Schema):
    log_loss: float
    brier: float
    accuracy: float
    matches: int


class ModelOut(Schema):
    version: str
    kind: str
    created_at: str
    test_scores: ScoresOut


class ErrorDetail(Schema):
    error: str
    message: str


class LiveCheckOut(Schema):
    match_id: int
    status: LiveStatus


class LiveMessageOut(Schema):
    type: Literal["snapshot", "update"]
    match_id: int
    model_version: str
    status: LiveStatus
    failure: ErrorDetail | None
    winning_team: Team | None
    last_data_at: datetime | None
    points: list[TimelinePointOut]
    objectives: list[ObjectiveMarkerOut]
    mid_boss: list[MidBossMarkerOut]
    players: list[PlayerOut]
    kills: list[KillOut]
    series_times: list[int]
    player_series: list[PlayerSeriesOut]
    item_events: list[ItemEventOut]
    swings: list[SwingOut]


class LiveErrorOut(Schema):
    type: Literal["error"] = "error"
    error: str
    message: str
