"""Pure scheduling logic: decides which reminders to present and when to wake up next.

No Qt, no Win32: fully unit-testable with a fake clock and repository. See
docs/ARCHITECTURE.md section 6.
"""

from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from remindme.domain.models import Reminder

CAP_SECONDS = 60
RESURFACE_SECONDS = 30 * 60
MIN_DELAY_SECONDS = 0.05


class Reason(StrEnum):
    STARTUP = "startup"
    TICK = "tick"
    RESUME = "resume"
    UNLOCK = "unlock"
    CLOCK = "clock"
    MUTATION = "mutation"


# Reasons after which a reminder that was already alerted, but left unresolved, is shown again.
RESURFACE_REASONS = frozenset({Reason.STARTUP, Reason.RESUME, Reason.UNLOCK})


class PendingReminderSource(Protocol):
    def pending_due(self, now: int) -> list[Reminder]: ...
    def earliest_pending_due_after(self, now: int) -> int | None: ...


@dataclass(frozen=True, slots=True)
class Evaluation:
    present: list[Reminder]
    next_delay: float


class SchedulerCore:
    def __init__(self, repo: PendingReminderSource):
        self._repo = repo

    def evaluate(self, now: int, reason: Reason) -> Evaluation:
        overdue = self._repo.pending_due(now)
        fresh = [r for r in overdue if r.alerted_for_due_at != r.due_at]
        stale = [
            r
            for r in overdue
            if r.alerted_for_due_at == r.due_at
            and reason in RESURFACE_REASONS
            and (r.last_surfaced_at is None or now - r.last_surfaced_at >= RESURFACE_SECONDS)
        ]
        present = fresh + stale

        next_due = self._repo.earliest_pending_due_after(now)
        if next_due is None:
            delay = float(CAP_SECONDS)
        else:
            delay = min(max(next_due - now, MIN_DELAY_SECONDS), CAP_SECONDS)
        return Evaluation(present, delay)
