import pytest

from predictlock.api_client import ReadBudget


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0
        self.sleeps: list[float] = []

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


def make_budget(clock: FakeClock, limit_mb: float = 100.0) -> ReadBudget:
    return ReadBudget(limit_mb=limit_mb, headroom=0.1, clock=clock, sleep=clock.sleep)


def test_charges_apply_the_metadata_multiplier() -> None:
    budget = make_budget(FakeClock())

    budget.charge(10_000_000)

    assert budget.spent_mb() == pytest.approx(27.0)


def test_charges_expire_after_an_hour() -> None:
    clock = FakeClock()
    budget = make_budget(clock)
    budget.charge(10_000_000)

    clock.now = 3600.0

    assert budget.spent_mb() == 0.0


def test_does_not_wait_while_under_the_limit() -> None:
    clock = FakeClock()
    budget = make_budget(clock)
    budget.charge(10_000_000)

    budget.wait_for_room()

    assert clock.sleeps == []


def test_waits_for_the_oldest_charge_to_expire_near_the_limit() -> None:
    clock = FakeClock()
    budget = make_budget(clock)
    budget.charge(20_000_000)
    clock.now = 600.0
    budget.charge(20_000_000)

    budget.wait_for_room()

    assert clock.sleeps == [3000.0]
    assert budget.spent_mb() == pytest.approx(54.0)
