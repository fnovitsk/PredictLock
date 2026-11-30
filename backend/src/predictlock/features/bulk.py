from dataclasses import dataclass

import pandas as pd

from predictlock.features.state import (
    OBJECTIVE_FIELDS,
    SNAPSHOT_FIELDS,
    STATE_COLUMNS,
    TIME_COLUMN,
    StateField,
    objective_field,
    state_column,
)
from predictlock.teams import Team

KEY = ["match_id", TIME_COLUMN]
LABEL = "label"
COUNT = "count"
EVENT_COLUMNS = ["match_id", LABEL, TIME_COLUMN]


@dataclass(frozen=True)
class BulkTables:
    players: pd.DataFrame
    player_stats: pd.DataFrame
    deaths: pd.DataFrame
    objectives: pd.DataFrame
    mid_boss: pd.DataFrame


EVENT_FIELDS = (*dict.fromkeys(OBJECTIVE_FIELDS.values()), StateField.MID_BOSS_CLAIMS, StateField.ALIVE)
EVENT_STATE_COLUMNS = [state_column(team, field) for team in Team for field in EVENT_FIELDS]


def bulk_states(tables: BulkTables) -> pd.DataFrame:
    snapshots = _snapshot_totals(tables)
    states = snapshots.merge(event_states(tables, snapshots[KEY]), on=KEY)
    return states[["match_id", *STATE_COLUMNS]].sort_values(KEY).reset_index(drop=True)


def event_states(tables: BulkTables, times: pd.DataFrame) -> pd.DataFrame:
    counts = _counts_at(_timed_events(tables), times[KEY], _event_labels())
    states = counts.merge(_team_sizes(tables.players), on="match_id", how="left")
    for team in Team:
        states[state_column(team, StateField.ALIVE)] = (
            states[_size_label(team)] - states[_deaths_label(team)] + states[_respawns_label(team)]
        )
    return states[[*KEY, *EVENT_STATE_COLUMNS]].sort_values(KEY).reset_index(drop=True)


def _snapshot_totals(tables: BulkTables) -> pd.DataFrame:
    stats = tables.player_stats.merge(_player_teams(tables.players), on=["match_id", "player_slot"])
    totals = stats.groupby(["match_id", "time_stamp_s", "team"])[list(SNAPSHOT_FIELDS)].sum().unstack("team")
    totals.columns = [state_column(Team(team), StateField(field)) for field, team in totals.columns]
    columns = [state_column(team, field) for team in Team for field in SNAPSHOT_FIELDS]
    totals = totals.reindex(columns=columns, fill_value=0).fillna(0).astype("int64")
    return totals.rename_axis(index={"time_stamp_s": TIME_COLUMN}).reset_index()


def _team_sizes(players: pd.DataFrame) -> pd.DataFrame:
    sizes = players.groupby(["match_id", "team"]).size().unstack("team")
    sizes = sizes.reindex(columns=list(Team), fill_value=0).fillna(0).astype("int64")
    sizes.columns = [_size_label(Team(team)) for team in sizes.columns]
    return sizes.reset_index()


def _timed_events(tables: BulkTables) -> pd.DataFrame:
    return pd.concat(
        [
            *_death_events(tables.deaths, tables.players),
            _objective_events(tables.objectives),
            _mid_boss_events(tables.mid_boss),
        ],
        ignore_index=True,
    )


def _death_events(deaths: pd.DataFrame, players: pd.DataFrame) -> list[pd.DataFrame]:
    victims = deaths.merge(
        _player_teams(players).rename(columns={"player_slot": "victim_slot"}), on=["match_id", "victim_slot"]
    )
    victims = victims.sort_values(["match_id", "victim_slot", "game_time_s"], kind="stable")
    teams = victims["team"].map(Team)
    started = _events(victims["match_id"], teams.map(_deaths_label), victims["game_time_s"])
    respawned = _events(victims["match_id"], teams.map(_respawns_label), _respawn_times(victims))
    return [started, respawned]


def _respawn_times(victims: pd.DataFrame) -> pd.Series:
    timer_end = victims["game_time_s"] + victims["death_duration_s"]
    next_death = victims.groupby(["match_id", "victim_slot"])["game_time_s"].shift(-1)
    return timer_end.where(next_death.isna() | (timer_end <= next_death), next_death)


def _objective_events(objectives: pd.DataFrame) -> pd.DataFrame:
    fields = objectives["objective"].map(objective_field)
    destroyed = objectives[fields.notna() & objectives["destroyed_time_s"].notna()]
    labels = [
        state_column(Team(team), field)
        for team, field in zip(destroyed["destroyer_team"], fields[destroyed.index], strict=True)
    ]
    return _events(destroyed["match_id"], pd.Series(labels, index=destroyed.index), destroyed["destroyed_time_s"])


def _mid_boss_events(mid_boss: pd.DataFrame) -> pd.DataFrame:
    claimed = mid_boss[mid_boss["team_claimed"].notna()]
    labels = claimed["team_claimed"].map(lambda team: state_column(Team(team), StateField.MID_BOSS_CLAIMS))
    return _events(claimed["match_id"], labels, claimed["destroyed_time_s"])


def _events(match_ids: pd.Series, labels: pd.Series, times: pd.Series) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "match_id": match_ids.astype("int64").to_numpy(),
            LABEL: labels.astype(str).to_numpy(),
            TIME_COLUMN: times.astype("int64").to_numpy(),
        },
        columns=EVENT_COLUMNS,
    )


def _counts_at(events: pd.DataFrame, times: pd.DataFrame, labels: list[str]) -> pd.DataFrame:
    key_types = {"match_id": "int64", LABEL: "str", TIME_COLUMN: "int64"}
    grid = times.merge(pd.DataFrame({LABEL: labels}), how="cross").astype(key_types)
    ordered = events.astype(key_types).sort_values(TIME_COLUMN, kind="stable")
    ordered[COUNT] = ordered.groupby(["match_id", LABEL]).cumcount() + 1
    counted = pd.merge_asof(
        grid.sort_values(TIME_COLUMN, kind="stable"),
        ordered,
        on=TIME_COLUMN,
        by=["match_id", LABEL],
        direction="backward",
    )
    counted[COUNT] = counted[COUNT].fillna(0).astype("int64")
    wide = counted.pivot_table(index=KEY, columns=LABEL, values=COUNT, aggfunc="max", fill_value=0)
    return wide.reindex(columns=labels, fill_value=0).astype("int64").reset_index()


def _event_labels() -> list[str]:
    counted_fields = [*dict.fromkeys(OBJECTIVE_FIELDS.values()), StateField.MID_BOSS_CLAIMS]
    return [
        label
        for team in Team
        for label in (
            *(state_column(team, field) for field in counted_fields),
            _deaths_label(team),
            _respawns_label(team),
        )
    ]


def _player_teams(players: pd.DataFrame) -> pd.DataFrame:
    return players[["match_id", "player_slot", "team"]]


def _size_label(team: Team) -> str:
    return f"{team}_size"


def _deaths_label(team: Team) -> str:
    return f"{team}_deaths_started"


def _respawns_label(team: Team) -> str:
    return f"{team}_respawns"
