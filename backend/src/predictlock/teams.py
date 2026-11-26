from enum import StrEnum


class Team(StrEnum):
    HIDDEN_KING = "hidden_king"
    ARCHMOTHER = "archmother"


METADATA_TEAM_IDS: dict[int, Team] = {0: Team.HIDDEN_KING, 1: Team.ARCHMOTHER}

LIVE_TEAM_NUMBERS: dict[int, Team] = {2: Team.HIDDEN_KING, 3: Team.ARCHMOTHER}
