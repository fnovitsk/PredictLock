import pandas as pd

from predictlock.features.state import TIME_COLUMN, StateField, state_column
from predictlock.teams import Team

GAME_TIME = "game_time_s"
NET_WORTH_LEAD_SHARE = "net_worth_lead_share"


def diff_feature(field: StateField) -> str:
    return f"{field}_diff"


FEATURE_NAMES = (GAME_TIME, NET_WORTH_LEAD_SHARE, *(diff_feature(field) for field in StateField))


def features_from_state(states: pd.DataFrame) -> pd.DataFrame:
    features = pd.DataFrame(index=states.index)
    features[GAME_TIME] = states[TIME_COLUMN]
    for field in StateField:
        features[diff_feature(field)] = _team_value(states, Team.HIDDEN_KING, field) - _team_value(
            states, Team.ARCHMOTHER, field
        )
    features[NET_WORTH_LEAD_SHARE] = _net_worth_lead_share(states)
    return features[list(FEATURE_NAMES)].astype(float)


def _net_worth_lead_share(states: pd.DataFrame) -> pd.Series:
    hidden_king = _team_value(states, Team.HIDDEN_KING, StateField.NET_WORTH).astype(float)
    archmother = _team_value(states, Team.ARCHMOTHER, StateField.NET_WORTH).astype(float)
    total = hidden_king + archmother
    return ((hidden_king - archmother) / total.where(total > 0)).fillna(0.0)


def _team_value(states: pd.DataFrame, team: Team, field: StateField) -> pd.Series:
    return states[state_column(team, field)]
