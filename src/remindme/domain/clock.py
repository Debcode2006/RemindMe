"""Time source. Injected everywhere so tests control time."""

import time
from typing import Protocol


class Clock(Protocol):
    def now(self) -> int:
        """Current time as integer UTC epoch seconds."""
        ...


class SystemClock:
    def now(self) -> int:
        return int(time.time())
