from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

SWING_WINDOW_S = 30
MIN_SWING = 0.10
MAX_SWINGS = 5
EVENT_MARGIN_S = 5


class ProbabilityPoint(Protocol):
    @property
    def time_s(self) -> int: ...

    @property
    def p_hidden_king_win(self) -> float: ...


class TimedEvent(Protocol):
    @property
    def time_s(self) -> int: ...


@dataclass(frozen=True)
class SwingWindow:
    start_s: int
    end_s: int
    p_start: float
    p_end: float

    @property
    def change(self) -> float:
        return self.p_end - self.p_start

    def overlaps(self, other: "SwingWindow") -> bool:
        return self.start_s < other.end_s and other.start_s < self.end_s

    def continues(self, earlier: "SwingWindow") -> bool:
        return self.start_s == earlier.end_s and (self.change > 0) == (earlier.change > 0)

    def holds(self, event: TimedEvent) -> bool:
        return self.start_s - EVENT_MARGIN_S <= event.time_s <= self.end_s + EVENT_MARGIN_S


def find_swings(points: Sequence[ProbabilityPoint]) -> list[SwingWindow]:
    joined = _join_back_to_back(_separate_windows(points))
    largest = sorted(joined, key=lambda window: -abs(window.change))[:MAX_SWINGS]
    return sorted(largest, key=lambda window: window.start_s)


def _separate_windows(points: Sequence[ProbabilityPoint]) -> list[SwingWindow]:
    picked: list[SwingWindow] = []
    for candidate in sorted(_candidates(points), key=lambda window: -abs(window.change)):
        if not any(candidate.overlaps(window) for window in picked):
            picked.append(candidate)
    return sorted(picked, key=lambda window: window.start_s)


def _join_back_to_back(windows: Sequence[SwingWindow]) -> list[SwingWindow]:
    joined: list[SwingWindow] = []
    for window in windows:
        if joined and window.continues(joined[-1]):
            earlier = joined.pop()
            window = SwingWindow(earlier.start_s, window.end_s, earlier.p_start, window.p_end)
        joined.append(window)
    return joined


def _candidates(points: Sequence[ProbabilityPoint]) -> list[SwingWindow]:
    candidates = []
    for index, start in enumerate(points):
        largest = _largest_move_from(start, points[index + 1 :])
        if largest is not None and abs(largest.change) >= MIN_SWING:
            candidates.append(largest)
    return candidates


def _largest_move_from(start: ProbabilityPoint, later: Sequence[ProbabilityPoint]) -> SwingWindow | None:
    largest: SwingWindow | None = None
    for end in later:
        if end.time_s - start.time_s > SWING_WINDOW_S:
            break
        window = SwingWindow(start.time_s, end.time_s, start.p_hidden_king_win, end.p_hidden_king_win)
        if largest is None or abs(window.change) > abs(largest.change):
            largest = window
    return largest
