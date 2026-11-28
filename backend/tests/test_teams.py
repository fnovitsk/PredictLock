from predictlock.teams import BULK_TEAM_LABELS, LIVE_TEAM_NUMBERS, METADATA_TEAM_IDS, Team, opponent


def test_metadata_team_ids_map_to_teams() -> None:
    assert METADATA_TEAM_IDS == {0: Team.HIDDEN_KING, 1: Team.ARCHMOTHER}


def test_live_team_numbers_map_to_teams() -> None:
    assert LIVE_TEAM_NUMBERS == {2: Team.HIDDEN_KING, 3: Team.ARCHMOTHER}


def test_bulk_team_labels_map_to_teams() -> None:
    assert BULK_TEAM_LABELS == {"Team0": Team.HIDDEN_KING, "Team1": Team.ARCHMOTHER}


def test_all_numberings_cover_the_same_teams() -> None:
    assert (
        set(METADATA_TEAM_IDS.values())
        == set(LIVE_TEAM_NUMBERS.values())
        == set(BULK_TEAM_LABELS.values())
        == set(Team)
    )


def test_opponent_is_the_other_team() -> None:
    assert opponent(Team.HIDDEN_KING) is Team.ARCHMOTHER
    assert opponent(Team.ARCHMOTHER) is Team.HIDDEN_KING
