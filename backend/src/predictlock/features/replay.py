from collections.abc import Iterable
from dataclasses import dataclass

import numpy as np
import pandas as pd

from predictlock.features.bulk import BulkTables, event_states
from predictlock.features.state import STATE_COLUMNS, TIME_COLUMN, StateField, state_column
from predictlock.teams import Team, opponent

START_NET_WORTH = 600
START_LEVEL = 1
NET_WORTH = StateField.NET_WORTH.value
LEVEL = StateField.LEVEL.value
KILLS = StateField.KILLS.value
KILL_SOULS = "kill_souls"
DEATH_LOSS = "death_loss"
BOSS_SOULS = "boss_souls"
SOUL_SOURCES = {
    KILL_SOULS: ("gold_player", "gold_player_orbs", "gold_source_assists_gold", "gold_source_assists_gold_orbs"),
    DEATH_LOSS: ("gold_death_loss",),
    BOSS_SOULS: ("gold_boss", "gold_boss_orb"),
}
ANCHOR_COLUMNS = [NET_WORTH, LEVEL, KILLS, *SOUL_SOURCES]
DEATHS = "deaths"
ASSISTS = "assists"
LAST_HITS = "last_hits"
OBJECTIVE_DAMAGE = "objective_damage"
SUMMED_SNAPSHOT_COLUMNS = {
    **SOUL_SOURCES,
    LAST_HITS: ("creep_kills", "neutral_kills"),
    OBJECTIVE_DAMAGE: ("boss_damage",),
}
LINEAR_PLAYER_COLUMNS = ("player_damage", "player_healing", LAST_HITS, "denies", OBJECTIVE_DAMAGE)
PLAYER_ANCHOR_COLUMNS = [*ANCHOR_COLUMNS, DEATHS, ASSISTS, *LINEAR_PLAYER_COLUMNS]


@dataclass(frozen=True)
class Gaps:
    start: np.ndarray
    end: np.ndarray
    times: np.ndarray
    before: pd.DataFrame
    change: pd.DataFrame

    @property
    def linear_share(self) -> np.ndarray:
        span = np.where(self.end > self.start, self.end - self.start, 1)
        return (self.times - self.start) / span

    def event_share(self, event_times: np.ndarray) -> np.ndarray:
        done_before = np.searchsorted(event_times, self.start, side="right")
        inside = np.searchsorted(event_times, self.end, side="right") - done_before
        done = np.searchsorted(event_times, self.times, side="right") - done_before
        return np.where(inside > 0, done / np.maximum(inside, 1), self.linear_share)


def replay_states(tables: BulkTables, times: Iterable[int]) -> pd.DataFrame:
    match_id = int(tables.players["match_id"].iloc[0])
    query = np.unique(np.asarray(list(times), dtype="int64"))
    states = event_states(tables, pd.DataFrame({"match_id": match_id, TIME_COLUMN: query}))
    for team in Team:
        for field, values in _filled_team_values(tables, team, query).items():
            states[state_column(team, field)] = values
    return states[["match_id", *STATE_COLUMNS]]


def _filled_team_values(tables: BulkTables, team: Team, times: np.ndarray) -> dict[StateField, np.ndarray]:
    events = _team_event_times(tables, team)
    gaps = _gaps(_team_anchors(tables, team), times)
    return _filled_values(gaps, {**events, KILLS: events[KILL_SOULS]})


def replay_player_values(tables: BulkTables, slot: int, times: Iterable[int]) -> dict[str, np.ndarray]:
    query = np.asarray(list(times), dtype="int64")
    team = Team(tables.players.loc[tables.players["player_slot"] == slot, "team"].iloc[0])
    team_events = _team_event_times(tables, team)
    deaths = tables.deaths
    own_kills = deaths[deaths["by_enemy_hero"].fillna(False).astype(bool) & (deaths["killer_slot"] == slot)]
    own_deaths = _sorted_times(deaths.loc[deaths["victim_slot"] == slot, "game_time_s"])
    gaps = _gaps(_player_anchors(tables, slot), query)
    filled = _filled_values(
        gaps,
        {**team_events, DEATH_LOSS: own_deaths, KILLS: _sorted_times(own_kills["game_time_s"])},
    )
    return {
        NET_WORTH: filled[StateField.NET_WORTH],
        LEVEL: filled[StateField.LEVEL],
        KILLS: filled[StateField.KILLS],
        DEATHS: _event_filled(gaps, DEATHS, own_deaths),
        ASSISTS: _event_filled(gaps, ASSISTS, team_events[KILL_SOULS]),
        **{column: _event_filled(gaps, column, np.array([])) for column in LINEAR_PLAYER_COLUMNS},
    }


def _filled_values(gaps: Gaps, events: dict[str, np.ndarray]) -> dict[StateField, np.ndarray]:
    kill_share = gaps.event_share(events[KILL_SOULS])
    boss_share = gaps.event_share(events[BOSS_SOULS])
    loss_share = gaps.event_share(events[DEATH_LOSS])
    change = gaps.change
    other_souls = change[NET_WORTH] - change[KILL_SOULS] - change[BOSS_SOULS] + change[DEATH_LOSS]
    net_worth = (
        gaps.before[NET_WORTH]
        + other_souls * gaps.linear_share
        + change[KILL_SOULS] * kill_share
        + change[BOSS_SOULS] * boss_share
        - change[DEATH_LOSS] * loss_share
    )
    return {
        StateField.NET_WORTH: net_worth.to_numpy(),
        StateField.LEVEL: (gaps.before[LEVEL] + change[LEVEL] * gaps.linear_share).to_numpy(),
        StateField.KILLS: (gaps.before[KILLS] + change[KILLS] * gaps.event_share(events[KILLS])).to_numpy(),
    }


def _event_filled(gaps: Gaps, column: str, event_times: np.ndarray) -> np.ndarray:
    return (gaps.before[column] + gaps.change[column] * gaps.event_share(event_times)).to_numpy()


def _gaps(anchors: pd.DataFrame, times: np.ndarray) -> Gaps:
    anchor_times = anchors.index.to_numpy()
    clipped = np.clip(times, anchor_times[0], anchor_times[-1])
    end_index = np.maximum(np.searchsorted(anchor_times, clipped, side="left"), 1).clip(max=len(anchor_times) - 1)
    start_index = end_index - 1 if len(anchor_times) > 1 else end_index
    before = anchors.iloc[start_index].reset_index(drop=True)
    after = anchors.iloc[end_index].reset_index(drop=True)
    return Gaps(
        start=anchor_times[start_index],
        end=anchor_times[end_index],
        times=clipped,
        before=before,
        change=after - before,
    )


def _team_anchors(tables: BulkTables, team: Team) -> pd.DataFrame:
    return _anchors(tables, _team_slots(tables, team), ANCHOR_COLUMNS)


def _player_anchors(tables: BulkTables, slot: int) -> pd.DataFrame:
    return _anchors(tables, pd.Series([slot]), PLAYER_ANCHOR_COLUMNS)


def _anchors(tables: BulkTables, slots: pd.Series, columns: list[str]) -> pd.DataFrame:
    stats = tables.player_stats[tables.player_stats["player_slot"].isin(slots)].copy()
    for name in columns:
        if name in SUMMED_SNAPSHOT_COLUMNS:
            stats[name] = stats[list(SUMMED_SNAPSHOT_COLUMNS[name])].sum(axis=1)
    snapshots = stats.groupby("time_stamp_s")[columns].sum().astype("float64")
    return pd.concat([_start_anchor(len(slots), columns), snapshots[snapshots.index > 0]])


def _start_anchor(team_size: int, columns: list[str]) -> pd.DataFrame:
    values = {
        **dict.fromkeys(columns, 0.0),
        NET_WORTH: float(START_NET_WORTH * team_size),
        LEVEL: float(START_LEVEL * team_size),
    }
    return pd.DataFrame([values], index=pd.Index([0], name="time_stamp_s"))


def _team_event_times(tables: BulkTables, team: Team) -> dict[str, np.ndarray]:
    deaths = tables.deaths
    enemy_slots = _team_slots(tables, opponent(team))
    kills = deaths[deaths["by_enemy_hero"].fillna(False).astype(bool) & deaths["victim_slot"].isin(enemy_slots)]
    own_deaths = deaths[deaths["victim_slot"].isin(_team_slots(tables, team))]
    objectives = tables.objectives[tables.objectives["destroyer_team"] == team.value]
    claims = tables.mid_boss[tables.mid_boss["team_claimed"] == team.value]
    return {
        KILL_SOULS: _sorted_times(kills["game_time_s"]),
        DEATH_LOSS: _sorted_times(own_deaths["game_time_s"]),
        BOSS_SOULS: _sorted_times(pd.concat([objectives["destroyed_time_s"], claims["destroyed_time_s"]])),
    }


def _team_slots(tables: BulkTables, team: Team) -> pd.Series:
    players = tables.players
    return players.loc[players["team"] == team.value, "player_slot"]


def _sorted_times(times: pd.Series) -> np.ndarray:
    return np.sort(times.dropna().to_numpy(dtype="float64"))
