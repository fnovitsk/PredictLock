from enum import StrEnum

from predictlock.teams import Team

TIME_COLUMN = "time_s"


class StateField(StrEnum):
    NET_WORTH = "net_worth"
    KILLS = "kills"
    LEVEL = "level"
    ALIVE = "alive"
    GUARDIANS = "guardians"
    WALKERS = "walkers"
    BASE_GUARDIANS = "base_guardians"
    SHRINES = "shrines"
    PATRON_PHASE_1 = "patron_phase_1"
    MID_BOSS_CLAIMS = "mid_boss_claims"


SNAPSHOT_FIELDS = (StateField.NET_WORTH, StateField.KILLS, StateField.LEVEL)

OBJECTIVE_FIELDS: dict[str, StateField] = {
    "Tier1Lane": StateField.GUARDIANS,
    "Tier2Lane": StateField.WALKERS,
    "BarrackBossLane": StateField.BASE_GUARDIANS,
    "TitanShieldGenerator": StateField.SHRINES,
    "Titan": StateField.PATRON_PHASE_1,
}


def state_column(team: Team, field: StateField) -> str:
    return f"{team}_{field}"


STATE_COLUMNS = (TIME_COLUMN, *(state_column(team, field) for team in Team for field in StateField))


def objective_field(objective: str) -> StateField | None:
    return OBJECTIVE_FIELDS.get(objective.rstrip("0123456789"))
