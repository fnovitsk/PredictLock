from enum import StrEnum


class Team(StrEnum):
    HIDDEN_KING = "hidden_king"
    ARCHMOTHER = "archmother"


METADATA_TEAM_IDS: dict[int, Team] = {0: Team.HIDDEN_KING, 1: Team.ARCHMOTHER}

LIVE_TEAM_NUMBERS: dict[int, Team] = {2: Team.HIDDEN_KING, 3: Team.ARCHMOTHER}

BULK_TEAM_LABELS: dict[str, Team] = {"Team0": Team.HIDDEN_KING, "Team1": Team.ARCHMOTHER}


def opponent(team: Team) -> Team:
    return Team.ARCHMOTHER if team is Team.HIDDEN_KING else Team.HIDDEN_KING
