from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict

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


class TimelineOut(Schema):
    match_id: int
    start_time: datetime
    duration_s: int
    winning_team: Team | None
    leaver_count: int
    model_version: str
    snapshot_times: list[int]
    points: list[TimelinePointOut]
    objectives: list[ObjectiveMarkerOut]
    mid_boss: list[MidBossMarkerOut]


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


class LiveErrorOut(Schema):
    type: Literal["error"] = "error"
    error: str
    message: str
