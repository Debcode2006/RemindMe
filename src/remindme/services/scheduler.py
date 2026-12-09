"""Drives `SchedulerCore`: owns the capped timer, coalesces trigger bursts, re-arms on every
evaluation, and never lets one failure stop scheduling. See docs/ARCHITECTURE.md section 6.
"""

import logging

from PySide6.QtCore import QObject, QTimer, Signal

from remindme.domain.clock import Clock
from remindme.services.scheduler_core import CAP_SECONDS, RESURFACE_REASONS, Reason, SchedulerCore

logger = logging.getLogger(__name__)

COALESCE_MS = 500
GAP_FACTOR = 2  # a gap this many times the cap between ticks means a wake-up event was missed

# Reasons that can resurface a stale reminder outrank the ones that cannot, when a burst of
# triggers is coalesced; among reasons of the same rank the latest one wins.
_RANK = {reason: int(reason in RESURFACE_REASONS) for reason in Reason}


class Scheduler(QObject):
    due = Signal(list)  # list[Reminder] to present
    evaluation_failed = Signal(str)

    def __init__(self, core: SchedulerCore, clock: Clock, parent: QObject | None = None):
        super().__init__(parent)
        self._core = core
        self._clock = clock
        self._last_tick_at: int | None = None
        self._pending_reason: Reason | None = None

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._on_timer)

        self._coalesce = QTimer(self)
        self._coalesce.setSingleShot(True)
        self._coalesce.setInterval(COALESCE_MS)
        self._coalesce.timeout.connect(self._on_coalesced)

    def start(self) -> None:
        """Run the first evaluation. Call once, after the app's other startup wiring."""
        self._evaluate(Reason.STARTUP)

    def notify(self, reason: Reason) -> None:
        """Queue a trigger (system event or reminder mutation); coalesced for 500 ms."""
        if self._pending_reason is None or _RANK[reason] >= _RANK[self._pending_reason]:
            self._pending_reason = reason
        self._coalesce.start()

    def _on_coalesced(self) -> None:
        reason = self._pending_reason
        self._pending_reason = None
        self._evaluate(reason)

    def _on_timer(self) -> None:
        now = self._clock.now()
        gap = self._last_tick_at is not None and now - self._last_tick_at > CAP_SECONDS * GAP_FACTOR
        self._evaluate(Reason.RESUME if gap else Reason.TICK)

    def _evaluate(self, reason: Reason) -> None:
        now = self._clock.now()
        self._last_tick_at = now
        delay: float = CAP_SECONDS
        try:
            evaluation = self._core.evaluate(now, reason)
        except Exception:
            logger.exception("scheduler evaluation failed (reason=%s)", reason)
            self.evaluation_failed.emit(str(reason))
        else:
            delay = evaluation.next_delay
            if evaluation.present:
                self.due.emit(evaluation.present)
        finally:
            self._timer.start(int(delay * 1000))
