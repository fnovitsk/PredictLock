import time
from collections import deque
from collections.abc import Callable

METADATA_COST_MULTIPLIER = 2.7
HOURLY_LIMIT_MB = 65_000.0
WINDOW_S = 3600.0
BYTES_PER_MB = 1_000_000


class ReadBudget:
    def __init__(
        self,
        limit_mb: float = HOURLY_LIMIT_MB,
        headroom: float = 0.1,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._usable_mb = limit_mb * (1 - headroom)
        self._clock = clock
        self._sleep = sleep
        self._charges: deque[tuple[float, float]] = deque()

    def charge(self, read_compressed_bytes: int) -> None:
        cost_mb = read_compressed_bytes / BYTES_PER_MB * METADATA_COST_MULTIPLIER
        self._charges.append((self._clock(), cost_mb))

    def spent_mb(self) -> float:
        self._forget_expired()
        return sum(cost for _, cost in self._charges)

    def wait_for_room(self) -> None:
        while self.spent_mb() >= self._usable_mb:
            oldest_at, _ = self._charges[0]
            self._sleep(oldest_at + WINDOW_S - self._clock())

    def _forget_expired(self) -> None:
        cutoff = self._clock() - WINDOW_S
        while self._charges and self._charges[0][0] <= cutoff:
            self._charges.popleft()
