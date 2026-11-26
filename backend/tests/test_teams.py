from predictlock.teams import LIVE_TEAM_NUMBERS, METADATA_TEAM_IDS, Team


def test_metadata_team_ids_map_to_teams() -> None:
    assert METADATA_TEAM_IDS == {0: Team.HIDDEN_KING, 1: Team.ARCHMOTHER}


def test_live_team_numbers_map_to_teams() -> None:
    assert LIVE_TEAM_NUMBERS == {2: Team.HIDDEN_KING, 3: Team.ARCHMOTHER}


def test_both_numberings_cover_the_same_teams() -> None:
    assert set(METADATA_TEAM_IDS.values()) == set(LIVE_TEAM_NUMBERS.values()) == set(Team)
