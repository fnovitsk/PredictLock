from bisect import bisect_left
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from typing import Any

from predictlock.features.state import StateField, state_column
from predictlock.replay.timeline import Player, PlayerSeries
from predictlock.teams import Team

PLAYER_FIELDS = {
    StateField.NET_WORTH: "net_worth",
    StateField.KILLS: "kills",
    StateField.LEVEL: "level",
    StateField.ALIVE: "alive",
}

SERIES_FIELDS = (
    "net_worth",
    "kills",
    "deaths",
    "assists",
    "level",
    "player_damage",
    "player_healing",
    "last_hits",
    "denies",
    "objective_damage",
)

ENTITY_INDEX_MASK = 0x3FFF
TICKS_PER_SECOND = 64

TeamTotals = dict[str, int]
TickTime = Callable[[int], float]


@dataclass(frozen=True)
class _Player:
    team: Team
    hero_id: int
    name: str | None
    pawn_index: int | None
    totals: tuple[int, ...]
    stats: tuple[int, ...]


@dataclass
class _History:
    ticks: list[int] = field(default_factory=list)
    stats: list[tuple[int, ...]] = field(default_factory=list)

    def add(self, tick: int, stats: tuple[int, ...]) -> None:
        if self.stats and stats == self.stats[-1]:
            return
        if self.ticks and tick < self.ticks[-1] + TICKS_PER_SECOND:
            self.stats[-1] = stats
            return
        self.ticks.append(tick)
        self.stats.append(stats)

    def before(self, tick_time: TickTime, limit_s: float) -> tuple[int, ...] | None:
        index = bisect_left(self.ticks, limit_s, key=tick_time) - 1
        return self.stats[index] if index >= 0 else None


class PlayerTracker:
    def __init__(self) -> None:
        self._players: dict[int, _Player] = {}
        self._histories: dict[int, _History] = {}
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
            self._players[int(values["entity"])] = _player(team, values)

    def before(self, tick_time: TickTime, limit_s: float) -> TeamTotals | None:
        index = bisect_left(self._ticks, limit_s, key=tick_time) - 1
        return self._totals[index] if index >= 0 else None

    def players(self) -> list[Player]:
        return [_public_player(slot, player) for slot, player in self._ordered()]

    def series(self, times: list[int], tick_time: TickTime) -> list[PlayerSeries]:
        return [self._series(slot, times, tick_time) for slot, _ in self._ordered()]

    def slot_for_entity(self, entity_index: int) -> int | None:
        return next((slot for slot, player in self._players.items() if player.pawn_index == entity_index), None)

    def team_of(self, slot: int) -> Team | None:
        player = self._players.get(slot)
        return player.team if player is not None else None

    def _series(self, slot: int, times: list[int], tick_time: TickTime) -> PlayerSeries:
        history = self._histories.get(slot, _History())
        empty = tuple(0 for _ in SERIES_FIELDS)
        rows = [history.before(tick_time, time + 1) or empty for time in times]
        return PlayerSeries(slot=slot, **{name: [row[i] for row in rows] for i, name in enumerate(SERIES_FIELDS)})

    def _ordered(self) -> list[tuple[int, _Player]]:
        return sorted(self._players.items(), key=lambda item: (list(Team).index(item[1].team), item[0]))

    def _close_tick(self) -> None:
        if self._tick is None or not self._players:
            return
        self._closed_tick = self._tick
        for slot, player in self._players.items():
            self._histories.setdefault(slot, _History()).add(self._tick, player.stats)
        totals = _team_totals(self._players.values())
        if not self._totals or totals != self._totals[-1]:
            self._ticks.append(self._tick)
            self._totals.append(totals)


def _player(team: Team, values: dict[str, Any]) -> _Player:
    pawn = values.get("pawn")
    return _Player(
        team=team,
        hero_id=_int(values, "hero_id"),
        name=_name(values),
        pawn_index=int(pawn) & ENTITY_INDEX_MASK if pawn is not None else None,
        totals=tuple(_int(values, name) for name in PLAYER_FIELDS.values()),
        stats=tuple(_int(values, name) for name in SERIES_FIELDS),
    )


def _public_player(slot: int, player: _Player) -> Player:
    stats = dict(zip(SERIES_FIELDS, player.stats, strict=True))
    return Player(
        slot=slot,
        team=player.team,
        hero_id=player.hero_id,
        kills=stats["kills"],
        deaths=stats["deaths"],
        assists=stats["assists"],
        net_worth=stats["net_worth"],
        level=stats["level"],
        name=player.name,
    )


def _name(values: dict[str, Any]) -> str | None:
    name = values.get("name")
    return (name.strip() or None) if isinstance(name, str) else None


def _int(values: dict[str, Any], name: str) -> int:
    return int(values.get(name) or 0)


def _team_totals(players: Iterable[_Player]) -> TeamTotals:
    totals = {state_column(team, state_field): 0 for team in Team for state_field in PLAYER_FIELDS}
    for player in players:
        for state_field, value in zip(PLAYER_FIELDS, player.totals, strict=True):
            totals[state_column(player.team, state_field)] += value
    return totals
