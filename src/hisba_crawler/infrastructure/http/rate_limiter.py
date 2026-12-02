import asyncio
import time


class RateLimiter:
    """Spaces calls at least ``1 / requests_per_second`` apart (shared across tasks)."""

    def __init__(self, requests_per_second: float) -> None:
        if requests_per_second <= 0:
            raise ValueError("requests_per_second must be positive")
        self._interval = 1.0 / requests_per_second
        self._next_slot = 0.0
        self._lock = asyncio.Lock()

    async def acquire(self) -> None:
        async with self._lock:
            now = time.monotonic()
            if (delay := self._next_slot - now) > 0:
                await asyncio.sleep(delay)
            self._next_slot = max(now, self._next_slot) + self._interval
