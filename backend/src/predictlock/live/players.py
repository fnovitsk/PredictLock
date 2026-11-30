from bisect import bisect_left
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from predictlock.features.state import StateField, state_column
from predictlock.teams import Team

PLAYER_FIELDS = {
    StateField.NET_WORTH: "net_worth",
    StateField.KILLS: "kills",
    StateField.LEVEL: "level",
    StateField.ALIVE: "alive",
}

TeamTotals = dict[str, int]


@dataclass(frozen=True)
class _Player:
    team: Team
    values: tuple[int, ...]


class PlayerTotals:
    def __init__(self) -> None:
        self._players: dict[int, _Player] = {}
        self._tick: int | None = None
        self._closed_tick: int | None = None
        self._ticks: list[int] = []
        self._totals: list[TeamTotals] = []

    @property
    def first_tick(self) -> int | None:
        return self._ticks[0] if self._ticks else None

    @property
    def latest_tick(self) -> int | None:
        return self._closed_tick

    def add_row(self, values: dict[str, Any]) -> None:
        tick = int(values["tick"])
        if self._tick is not None and tick < self._tick:
            return
        if self._tick is not None and tick > self._tick:
            self._close_tick()
        self._tick = tick
        team = values.get("team")
        if team is not None:
            self._players[int(values["entity"])] = _Player(team, _player_values(values))

    def before(self, tick_time: Callable[[int], float], limit_s: float) -> TeamTotals | None:
        index = bisect_left(self._ticks, limit_s, key=tick_time) - 1
        return self._totals[index] if index >= 0 else None

    def _close_tick(self) -> None:
        if self._tick is None or not self._players:
            return
        self._closed_tick = self._tick
        totals = _team_totals(self._players.values())
        if not self._totals or totals != self._totals[-1]:
            self._ticks.append(self._tick)
            self._totals.append(totals)


def _player_values(values: dict[str, Any]) -> tuple[int, ...]:
    return tuple(int(values.get(name) or 0) for name in PLAYER_FIELDS.values())


def _team_totals(players: Any) -> TeamTotals:
    totals = {state_column(team, field): 0 for team in Team for field in PLAYER_FIELDS}
    for player in players:
        for field, value in zip(PLAYER_FIELDS, player.values, strict=True):
            totals[state_column(player.team, field)] += value
    return totals
