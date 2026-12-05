"""Core data types. Instants are integer UTC epoch seconds everywhere in the domain."""

from dataclasses import dataclass
from enum import StrEnum


class Status(StrEnum):
    PENDING = "pending"
    COMPLETED = "completed"
    DELETED = "deleted"


class EventKind(StrEnum):
    CREATED = "created"
    EDITED = "edited"
    ALERTED = "alerted"
    COMPLETED = "completed"
    RESCHEDULED = "rescheduled"
    SNOOZED = "snoozed"
    DELETED = "deleted"
    RESTORED = "restored"
    REOPENED = "reopened"


@dataclass(frozen=True, slots=True)
class Reminder:
    id: int
    title: str
    due_at: int
    status: Status
    created_at: int
    updated_at: int
    completed_at: int | None = None
    deleted_at: int | None = None
    prev_status: Status | None = None
    alerted_for_due_at: int | None = None  # the due_at an alert was last shown for
    last_surfaced_at: int | None = None  # last time it appeared in an alert or recovery
    recurrence: str | None = None  # reserved for post-v1 recurring reminders

    def is_overdue(self, now: int) -> bool:
        """Overdue is derived: a pending reminder whose time has passed."""
        return self.status is Status.PENDING and self.due_at <= now


@dataclass(frozen=True, slots=True)
class ReminderDraft:
    title: str
    due_at: int


@dataclass(frozen=True, slots=True)
class Transition:
    """The result of applying a rule: the new reminder state plus its history event."""

    reminder: Reminder
    event: EventKind
    old_due_at: int | None = None
    new_due_at: int | None = None


@dataclass(frozen=True, slots=True)
class ReminderEvent:
    id: int
    reminder_id: int
    kind: EventKind
    at: int
    old_due_at: int | None
    new_due_at: int | None
