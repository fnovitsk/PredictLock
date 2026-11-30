from collections.abc import Callable
from dataclasses import dataclass
from enum import IntEnum
from typing import Any

from predictlock.features.state import StateField, objective_field
from predictlock.teams import Team

TickFilter = Callable[[int], bool]

DEAD_DELTA = "delete"
TEAM_KIND = "team"
PATRON_KIND = "patron"
BASE_GUARDIAN_KIND = "base_guardian"
COUNTED_ENTITIES: dict[str, tuple[StateField, int]] = {
    "guardian": (StateField.GUARDIANS, 3),
    "walker": (StateField.WALKERS, 3),
}
BASE_GUARDIAN_LANES = 3
SHRINES = 2


class ObjectiveClass(IntEnum):
    GUARDIAN = 5
    MID_BOSS = 8
    SHRINE = 28
    WALKER = 29
    BASE_GUARDIAN = 30
    PATRON_PHASE_1 = 31


EVENT_FIELDS = {ObjectiveClass.SHRINE: StateField.SHRINES, ObjectiveClass.PATRON_PHASE_1: StateField.PATRON_PHASE_1}


@dataclass(frozen=True)
class ObjectiveKill:
    tick: int
    owner: Team
    objective_class: ObjectiveClass
    mask_bit: int | None


@dataclass
class _Entity:
    kind: str
    owner: Team
    lane: int | None
    first_tick: int
    death_tick: int | None = None

    def standing(self, seen: TickFilter) -> bool:
        return self.death_tick is None or not seen(self.death_tick)


class ObjectiveTracker:
    def __init__(self) -> None:
        self._entities: dict[tuple[str, int], _Entity] = {}
        self._bosses_alive: dict[Team, tuple[int, int]] = {}
        self._kills: list[ObjectiveKill] = []

    @property
    def baseline_tick(self) -> int | None:
        ticks = [entity.first_tick for entity in self._entities.values()]
        return min(ticks) if ticks else None

    def add_entity_row(self, values: dict[str, Any]) -> None:
        owner = values.get("team")
        if owner is None:
            return
        tick = int(values["tick"])
        if values["kind"] == TEAM_KIND:
            self._add_bosses_alive(owner, tick, values.get("bosses_alive"))
            return
        entity = self._entities.setdefault(
            (values["kind"], int(values["entity"])),
            _Entity(kind=values["kind"], owner=owner, lane=values.get("lane"), first_tick=tick),
        )
        if entity.death_tick is None and _is_dead(values):
            entity.death_tick = tick

    def add_kill(self, kill: ObjectiveKill) -> None:
        if kill not in self._kills:
            self._kills.append(kill)

    def destroyed(self, owner: Team, field: StateField, seen: TickFilter) -> int:
        if field is StateField.BASE_GUARDIANS:
            return BASE_GUARDIAN_LANES - len(self._standing_lanes(owner, seen))
        if field is StateField.SHRINES:
            return min(SHRINES, self._shrines_before_baseline(owner) + self._kills_after_baseline(owner, field, seen))
        if field is StateField.PATRON_PHASE_1:
            return min(1, self._kills_after_baseline(owner, field, seen))
        expected = next(total for counted, total in COUNTED_ENTITIES.values() if counted is field)
        return expected - sum(entity.standing(seen) for entity in self._of_field(owner, field))

    def lane_destroyed_at(self, owner: Team, tick: int) -> bool:
        before = self._standing_lanes(owner, lambda seen_tick: seen_tick < tick)
        after = self._standing_lanes(owner, lambda seen_tick: seen_tick <= tick)
        return len(after) < len(before)

    def kills(self) -> list[ObjectiveKill]:
        return sorted(self._kills, key=lambda kill: kill.tick)

    def _of_field(self, owner: Team, field: StateField) -> list[_Entity]:
        kinds = {kind for kind, (counted, _) in COUNTED_ENTITIES.items() if counted is field}
        return [entity for entity in self._entities.values() if entity.kind in kinds and entity.owner is owner]

    def _standing_lanes(self, owner: Team, seen: TickFilter) -> set[int | None]:
        return {
            entity.lane
            for entity in self._entities.values()
            if entity.kind == BASE_GUARDIAN_KIND and entity.owner is owner and entity.standing(seen)
        }

    def _add_bosses_alive(self, owner: Team, tick: int, bosses_alive: int | None) -> None:
        if bosses_alive is None:
            return
        current = self._bosses_alive.get(owner)
        if current is None or tick < current[0]:
            self._bosses_alive[owner] = (tick, int(bosses_alive))

    def _shrines_before_baseline(self, owner: Team) -> int:
        baseline = self._bosses_alive.get(owner)
        if baseline is None:
            return 0
        created = sum(entity.owner is owner and entity.first_tick <= baseline[0] for entity in self._entities.values())
        return SHRINES - max(0, min(SHRINES, baseline[1] - created))

    def _kills_after_baseline(self, owner: Team, field: StateField, seen: TickFilter) -> int:
        baseline = self.baseline_tick
        return sum(
            kill.owner is owner
            and EVENT_FIELDS.get(kill.objective_class) is field
            and (baseline is None or kill.tick > baseline)
            and seen(kill.tick)
            for kill in self._kills
        )


def objective_name(kill: ObjectiveKill) -> str | None:
    bit = kill.mask_bit
    if kill.objective_class is ObjectiveClass.PATRON_PHASE_1:
        return "Titan"
    if bit is None:
        return None
    names = {
        ObjectiveClass.GUARDIAN: f"Tier1Lane{bit}",
        ObjectiveClass.WALKER: f"Tier2Lane{bit - 4}",
        ObjectiveClass.BASE_GUARDIAN: f"BarrackBossLane{bit - 11}",
        ObjectiveClass.SHRINE: f"TitanShieldGenerator{bit - 9}",
    }
    return names.get(kill.objective_class)


def objective_tier(name: str) -> str | None:
    field = objective_field(name)
    return str(field) if field is not None else None


def _is_dead(values: dict[str, Any]) -> bool:
    return values.get("delta") == DEAD_DELTA or (values.get("life_state") or 0) != 0
