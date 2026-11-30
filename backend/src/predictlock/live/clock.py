import math
from bisect import bisect_right
from dataclasses import dataclass

TICKS_PER_SECOND = 64


@dataclass(frozen=True)
class _PauseState:
    from_tick: int
    paused_ticks: int
    pause_start_tick: int | None

    def paused_at(self, tick: int) -> int:
        running = tick - self.pause_start_tick if self.pause_start_tick is not None else 0
        return self.paused_ticks + max(running, 0)


class LiveClock:
    def __init__(self) -> None:
        self._game_start_s: float | None = None
        self._states: list[_PauseState] = []

    @property
    def ready(self) -> bool:
        return self._game_start_s is not None

    def observe(self, tick: int, game_start_s: float, paused_ticks: int, pause_start_tick: int | None) -> None:
        self._game_start_s = game_start_s
        state = _PauseState(tick, paused_ticks, pause_start_tick or None)
        if self._states and (tick < self._states[-1].from_tick or _same_pause(state, self._states[-1])):
            return
        self._states.append(state)

    def match_time_s(self, tick: int) -> float:
        if self._game_start_s is None:
            raise RuntimeError("the game start time hasn't arrived yet")
        return (tick - self._paused_at(tick)) / TICKS_PER_SECOND - self._game_start_s

    def match_second(self, tick: int) -> int:
        return math.floor(self.match_time_s(tick))

    def _paused_at(self, tick: int) -> int:
        index = bisect_right([state.from_tick for state in self._states], tick) - 1
        return self._states[index].paused_at(tick) if index >= 0 else 0


def _same_pause(state: _PauseState, previous: _PauseState) -> bool:
    return (state.paused_ticks, state.pause_start_tick) == (previous.paused_ticks, previous.pause_start_tick)
