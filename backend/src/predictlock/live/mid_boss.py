from dataclasses import dataclass

from predictlock.live.objectives import TickFilter
from predictlock.teams import Team

REJUV_PICKUP = 4


@dataclass(frozen=True)
class MidBossKill:
    tick: int


@dataclass(frozen=True)
class RejuvPickup:
    tick: int
    team: Team
    killer_team: Team | None


@dataclass(frozen=True)
class MidBossClaim:
    kill_tick: int
    team_killed: Team | None
    team_claimed: Team | None


class MidBossTracker:
    def __init__(self) -> None:
        self._kills: set[MidBossKill] = set()
        self._pickups: set[RejuvPickup] = set()
        self._connect: tuple[int, int, Team | None] | None = None

    def observe_connect(self, tick: int, kills_so_far: int, buff_holder: Team | None) -> None:
        if self._connect is None:
            self._connect = (tick, kills_so_far, buff_holder)

    def add_kill(self, kill: MidBossKill) -> None:
        self._kills.add(kill)

    def add_pickup(self, pickup: RejuvPickup) -> None:
        self._pickups.add(pickup)

    def claims(self) -> list[MidBossClaim]:
        return [self._claim(kill) for kill in sorted(self._kills_after_connect(), key=lambda kill: kill.tick)]

    def claims_by(self, team: Team, seen: TickFilter) -> int:
        counted = sum(claim.team_claimed is team and seen(claim.kill_tick) for claim in self.claims())
        return counted + int(self._credited_before_connect() is team)

    def _kills_after_connect(self) -> list[MidBossKill]:
        connect_tick = self._connect[0] if self._connect else None
        return [kill for kill in self._kills if connect_tick is None or kill.tick > connect_tick]

    def _credited_before_connect(self) -> Team | None:
        if self._connect is None or self._connect[1] == 0:
            return None
        return self._connect[2]

    def _claim(self, kill: MidBossKill) -> MidBossClaim:
        pickups = sorted((pickup for pickup in self._pickups if pickup.tick >= kill.tick), key=lambda p: p.tick)
        first = pickups[0] if pickups else None
        return MidBossClaim(
            kill_tick=kill.tick,
            team_killed=first.killer_team if first else None,
            team_claimed=first.team if first else None,
        )
