import math
from dataclasses import dataclass
from typing import Any

import pandas as pd

from predictlock.api_client.live import LiveQuery, LiveRow
from predictlock.features.state import STATE_COLUMNS, TIME_COLUMN, StateField, state_column
from predictlock.live.clock import LiveClock
from predictlock.live.mid_boss import REJUV_PICKUP, MidBossKill, MidBossTracker, RejuvPickup
from predictlock.live.objectives import (
    ObjectiveClass,
    ObjectiveKill,
    ObjectiveTracker,
    TickFilter,
    objective_name,
    objective_tier,
)
from predictlock.live.players import PLAYER_FIELDS, PlayerTracker
from predictlock.replay.timeline import (
    PATRON,
    PATRON_TIER,
    Kill,
    MidBossMarker,
    ObjectiveMarker,
    Player,
    PlayerSeries,
)
from predictlock.teams import Team, opponent

OBJECTIVE_FIELDS = (
    StateField.GUARDIANS,
    StateField.WALKERS,
    StateField.BASE_GUARDIANS,
    StateField.SHRINES,
    StateField.PATRON_PHASE_1,
)


@dataclass(frozen=True)
class _HeroKilled:
    tick: int
    victim: int
    attacker: int


class LiveStateBuilder:
    def __init__(self) -> None:
        self.clock = LiveClock()
        self._players = PlayerTracker()
        self._hero_kills: dict[tuple[int, int], _HeroKilled] = {}
        self._objectives = ObjectiveTracker()
        self._mid_boss = MidBossTracker()
        self._winner: Team | None = None
        self._game_over_tick: int | None = None
        self._street_brawl = False

    @property
    def ready(self) -> bool:
        return self.clock.ready and self._players.latest_tick is not None and self._objectives.baseline_tick is not None

    @property
    def street_brawl(self) -> bool:
        return self._street_brawl

    @property
    def winning_team(self) -> Team | None:
        return self._winner

    @property
    def ended(self) -> bool:
        return self._winner is not None

    def first_second(self) -> int | None:
        tick = self._players.first_tick
        return math.ceil(self.clock.match_time_s(tick)) if tick is not None and self.clock.ready else None

    def latest_second(self) -> int | None:
        tick = self._players.latest_tick
        return self.clock.match_second(tick) if tick is not None and self.clock.ready else None

    def end_second(self) -> int | None:
        tick = self._game_over_tick
        return self.clock.match_second(tick) if tick is not None and self.clock.ready else None

    def add(self, row: LiveRow) -> None:
        handlers = {
            LiveQuery.PLAYERS: self._players.add_row,
            LiveQuery.OBJECTIVES: self._objectives.add_entity_row,
            LiveQuery.RULES: self._add_rules,
            LiveQuery.EVENTS: self._add_event,
        }
        handlers[row.query](row.values)

    def states(self, seconds: list[int]) -> pd.DataFrame:
        return pd.DataFrame([self._state_at(second) for second in seconds], columns=list(STATE_COLUMNS))

    def objective_markers(self) -> list[ObjectiveMarker]:
        markers = [self._objective_marker(kill) for kill in self._objectives.kills()]
        markers = [marker for marker in markers if marker is not None]
        end = self.end_second()
        if end is not None and self._winner is not None:
            markers.append(ObjectiveMarker(time_s=end, objective=PATRON, tier=PATRON_TIER, destroyer_team=self._winner))
        return markers

    def players(self) -> list[Player]:
        return self._players.players()

    def player_series(self, times: list[int]) -> list[PlayerSeries]:
        return self._players.series(times, self.clock.match_time_s)

    def kills(self) -> list[Kill]:
        if not self.clock.ready:
            return []
        kills = [self._kill(event) for event in sorted(self._hero_kills.values(), key=lambda event: event.tick)]
        return [kill for kill in kills if kill is not None]

    def mid_boss_markers(self) -> list[MidBossMarker]:
        return [
            MidBossMarker(
                time_s=self.clock.match_second(claim.kill_tick),
                team_killed=claim.team_killed,
                team_claimed=claim.team_claimed,
            )
            for claim in self._mid_boss.claims()
        ]

    def _state_at(self, second: int) -> dict[str, Any]:
        seen = self._seen_by(second)
        state: dict[str, Any] = {TIME_COLUMN: second}
        state.update(self._players.before(self.clock.match_time_s, second + 1) or _empty_player_totals())
        for team in Team:
            for field in OBJECTIVE_FIELDS:
                state[state_column(team, field)] = self._objectives.destroyed(opponent(team), field, seen)
            state[state_column(team, StateField.MID_BOSS_CLAIMS)] = self._mid_boss.claims_by(team, seen)
        return state

    def _seen_by(self, second: int) -> TickFilter:
        return lambda tick: self.clock.match_second(tick) <= second

    def _add_rules(self, values: dict[str, Any]) -> None:
        tick = int(values["tick"])
        if values.get("game_start") is not None:
            self.clock.observe(
                tick, float(values["game_start"]), int(values.get("paused_ticks") or 0), values.get("pause_start_tick")
            )
        self._street_brawl = self._street_brawl or bool(values.get("street_brawl_state"))
        self._mid_boss.observe_connect(tick, int(values.get("mid_boss_kills") or 0), _buff_holder(values))
        if values.get("winning_team") is not None:
            self._set_winner(values["winning_team"], tick)

    def _add_event(self, values: dict[str, Any]) -> None:
        tick = int(values["tick"])
        source = values.get("source")
        if source == "boss_killed":
            self._add_boss_killed(tick, values)
        elif source == "rejuv_status" and values.get("rejuv_event") == REJUV_PICKUP and values.get("team") is not None:
            self._mid_boss.add_pickup(
                RejuvPickup(tick=tick, team=values["team"], killer_team=values.get("killer_team"))
            )
        elif source == "game_over" and values.get("team") is not None:
            self._set_winner(values["team"], tick)
        elif source == "hero_killed" and values.get("victim") is not None and values.get("attacker") is not None:
            victim = int(values["victim"])
            self._hero_kills[(tick, victim)] = _HeroKilled(tick=tick, victim=victim, attacker=int(values["attacker"]))

    def _add_boss_killed(self, tick: int, values: dict[str, Any]) -> None:
        objective_class = ObjectiveClass(int(values["objective_class"]))
        if objective_class is ObjectiveClass.MID_BOSS:
            self._mid_boss.add_kill(MidBossKill(tick=tick))
        elif values.get("team") is not None:
            mask_bit = values.get("mask_bit")
            self._objectives.add_kill(
                ObjectiveKill(
                    tick=tick,
                    owner=values["team"],
                    objective_class=objective_class,
                    mask_bit=int(mask_bit) if mask_bit is not None else None,
                )
            )

    def _kill(self, event: _HeroKilled) -> Kill | None:
        victim = self._players.slot_for_entity(event.victim)
        killer = self._players.slot_for_entity(event.attacker)
        if victim is None or killer is None or self._players.team_of(victim) == self._players.team_of(killer):
            return None
        return Kill(time_s=self.clock.match_second(event.tick), victim_slot=victim, killer_slot=killer)

    def _set_winner(self, team: Team, tick: int) -> None:
        if self._winner is None:
            self._winner = team
            self._game_over_tick = tick

    def _objective_marker(self, kill: ObjectiveKill) -> ObjectiveMarker | None:
        name = objective_name(kill)
        if name is None:
            return None
        if kill.objective_class is ObjectiveClass.BASE_GUARDIAN and not self._objectives.lane_destroyed_at(
            kill.owner, kill.tick
        ):
            return None
        return ObjectiveMarker(
            time_s=self.clock.match_second(kill.tick),
            objective=name,
            tier=objective_tier(name),
            destroyer_team=opponent(kill.owner),
        )


def _buff_holder(values: dict[str, Any]) -> Team | None:
    holders = {
        Team.HIDDEN_KING: int(values.get("hidden_king_rejuv_holders") or 0),
        Team.ARCHMOTHER: int(values.get("archmother_rejuv_holders") or 0),
    }
    holding = [team for team, count in holders.items() if count > 0]
    return holding[0] if len(holding) == 1 else None


def _empty_player_totals() -> dict[str, int]:
    return {state_column(team, field): 0 for team in Team for field in PLAYER_FIELDS}
