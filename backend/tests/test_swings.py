from dataclasses import dataclass

import pytest

from predictlock.swings import MAX_SWINGS, MIN_SWING, SWING_WINDOW_S, SwingWindow, find_swings


@dataclass(frozen=True)
class Point:
    time_s: int
    p_hidden_king_win: float


@dataclass(frozen=True)
class Event:
    time_s: int


def flat_with_jumps(jumps: dict[int, float], duration_s: int = 600) -> list[Point]:
    points = []
    p = 0.5
    for time in range(0, duration_s + 1, 10):
        p += jumps.get(time, 0.0)
        points.append(Point(time, p))
    return points


def test_flat_curve_has_no_swings() -> None:
    assert find_swings(flat_with_jumps({})) == []


def test_small_moves_are_not_swings() -> None:
    assert find_swings(flat_with_jumps({100: MIN_SWING / 2})) == []


def test_a_jump_is_one_swing_with_its_direction() -> None:
    swings = find_swings(flat_with_jumps({200: -0.2}))

    assert len(swings) == 1
    assert swings[0].start_s < 200 <= swings[0].end_s
    assert swings[0].change == pytest.approx(-0.2)


def test_moves_spread_over_more_than_the_window_are_not_one_swing() -> None:
    slow = {time: MIN_SWING * 0.6 for time in range(100, 100 + 3 * SWING_WINDOW_S, SWING_WINDOW_S + 10)}

    assert find_swings(flat_with_jumps(slow)) == []


def test_the_largest_swings_are_kept_in_time_order_without_overlap() -> None:
    jumps = {time: (0.11 + index / 100) * (-1) ** index for index, time in enumerate(range(50, 600, 60))}

    swings = find_swings(flat_with_jumps(jumps))

    assert len(swings) == MAX_SWINGS
    assert [swing.start_s for swing in swings] == sorted(swing.start_s for swing in swings)
    assert min(abs(swing.change) for swing in swings) >= 0.11 + (len(jumps) - MAX_SWINGS) / 100 - 1e-9
    assert not any(first.overlaps(second) for first, second in zip(swings, swings[1:], strict=False))


def test_back_to_back_moves_in_one_direction_are_one_swing() -> None:
    swings = find_swings(flat_with_jumps({100: 0.2, 130: 0.15}))

    assert [(swing.start_s, swing.end_s) for swing in swings] == [(70, 130)]
    assert swings[0].change == pytest.approx(0.35)


def test_a_longer_chain_of_moves_is_one_swing() -> None:
    swings = find_swings(flat_with_jumps({100: -0.2, 130: -0.15, 160: -0.12}))

    assert [(swing.start_s, swing.end_s) for swing in swings] == [(70, 160)]
    assert swings[0].change == pytest.approx(-0.47)


def test_back_to_back_moves_in_opposite_directions_stay_separate() -> None:
    swings = find_swings(flat_with_jumps({100: 0.2, 130: -0.15}))

    assert [(swing.start_s, swing.end_s) for swing in swings] == [(70, 100), (100, 130)]


def test_moves_with_a_pause_between_them_stay_separate() -> None:
    swings = find_swings(flat_with_jumps({100: 0.2, 140: 0.15}))

    assert [(swing.start_s, swing.end_s) for swing in swings] == [(70, 100), (110, 140)]


def test_moves_are_joined_before_the_largest_are_kept() -> None:
    single_moves = {50: 0.15, 110: -0.16, 170: 0.17, 230: -0.18, 290: 0.19}

    windows = [
        (swing.start_s, swing.end_s) for swing in find_swings(flat_with_jumps({**single_moves, 400: 0.12, 430: 0.12}))
    ]

    assert len(windows) == MAX_SWINGS
    assert (370, 430) in windows
    assert (20, 50) not in windows


def test_window_holds_events_just_around_it() -> None:
    window = SwingWindow(start_s=100, end_s=120, p_start=0.5, p_end=0.7)

    assert window.holds(Event(96)) and window.holds(Event(124))
    assert not window.holds(Event(90)) and not window.holds(Event(130))
