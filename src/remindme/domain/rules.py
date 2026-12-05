"""Reminder state rules as pure functions of (reminder, action, now).

Every function returns a `Transition` or raises `RuleViolation`; nothing here touches storage.
"""

import unicodedata
from dataclasses import replace

from remindme.domain.errors import RuleViolation, Violation
from remindme.domain.models import (
    EventKind,
    Reminder,
    ReminderDraft,
    Status,
    Transition,
)
from remindme.domain.rules_limits import CREATE_GRACE_SECONDS, MAX_TITLE_LENGTH


def normalize_title(title: str) -> str:
    """Trim, drop control characters, collapse whitespace; reject empty or over-long titles."""
    cleaned = "".join(
        " " if ch.isspace() else ch
        for ch in title
        if ch.isspace() or unicodedata.category(ch) != "Cc"
    )
    cleaned = " ".join(cleaned.split())
    if not cleaned:
        raise RuleViolation(Violation.EMPTY_TITLE)
    if len(cleaned) > MAX_TITLE_LENGTH:
        raise RuleViolation(Violation.TITLE_TOO_LONG)
    return cleaned


def validate_draft(draft: ReminderDraft, now: int) -> ReminderDraft:
    """Normalise a new reminder. A time up to 60 s in the past absorbs typing latency."""
    title = normalize_title(draft.title)
    if draft.due_at < now - CREATE_GRACE_SECONDS:
        raise RuleViolation(Violation.DUE_IN_PAST)
    return ReminderDraft(title=title, due_at=draft.due_at)


def _require(reminder: Reminder, status: Status, code: Violation) -> None:
    if reminder.status is not status:
        raise RuleViolation(code)


def _require_future(due_at: int, now: int) -> None:
    if due_at <= now:
        raise RuleViolation(Violation.DUE_IN_PAST)


def _with_new_due(reminder: Reminder, due_at: int, now: int) -> Reminder:
    """Change the due time and make the reminder eligible for a fresh alert."""
    return replace(
        reminder,
        due_at=due_at,
        updated_at=now,
        alerted_for_due_at=None,
        last_surfaced_at=None,
    )


def edit(
    reminder: Reminder, now: int, title: str | None = None, due_at: int | None = None
) -> Transition:
    _require(reminder, Status.PENDING, Violation.NOT_PENDING)
    new_title = normalize_title(title) if title is not None else reminder.title
    title_changed = new_title != reminder.title
    due_changed = due_at is not None and due_at != reminder.due_at
    if not title_changed and not due_changed:
        raise RuleViolation(Violation.NOTHING_TO_CHANGE)

    updated = replace(reminder, title=new_title, updated_at=now)
    if due_changed:
        _require_future(due_at, now)
        updated = _with_new_due(updated, due_at, now)
    return Transition(
        updated,
        EventKind.EDITED,
        old_due_at=reminder.due_at if due_changed else None,
        new_due_at=due_at if due_changed else None,
    )


def reschedule(reminder: Reminder, due_at: int, now: int, *, snooze: bool = False) -> Transition:
    _require(reminder, Status.PENDING, Violation.NOT_PENDING)
    _require_future(due_at, now)
    return Transition(
        _with_new_due(reminder, due_at, now),
        EventKind.SNOOZED if snooze else EventKind.RESCHEDULED,
        old_due_at=reminder.due_at,
        new_due_at=due_at,
    )


def complete(reminder: Reminder, now: int) -> Transition:
    _require(reminder, Status.PENDING, Violation.NOT_PENDING)
    done = replace(reminder, status=Status.COMPLETED, completed_at=now, updated_at=now)
    return Transition(done, EventKind.COMPLETED)


def reopen(reminder: Reminder, due_at: int, now: int) -> Transition:
    _require(reminder, Status.COMPLETED, Violation.NOT_COMPLETED)
    _require_future(due_at, now)
    reopened = replace(
        _with_new_due(reminder, due_at, now), status=Status.PENDING, completed_at=None
    )
    return Transition(reopened, EventKind.REOPENED, old_due_at=reminder.due_at, new_due_at=due_at)


def delete(reminder: Reminder, now: int) -> Transition:
    if reminder.status is Status.DELETED:
        raise RuleViolation(Violation.ALREADY_DELETED)
    deleted = replace(
        reminder,
        status=Status.DELETED,
        prev_status=reminder.status,
        deleted_at=now,
        updated_at=now,
    )
    return Transition(deleted, EventKind.DELETED)


def restore(reminder: Reminder, now: int) -> Transition:
    _require(reminder, Status.DELETED, Violation.NOT_DELETED)
    restored = replace(
        reminder,
        status=reminder.prev_status or Status.PENDING,
        prev_status=None,
        deleted_at=None,
        updated_at=now,
    )
    return Transition(restored, EventKind.RESTORED)


def mark_alerted(reminder: Reminder, now: int) -> Transition:
    """Record that an alert for the current due time was shown. Not a user edit."""
    _require(reminder, Status.PENDING, Violation.NOT_PENDING)
    shown = replace(reminder, alerted_for_due_at=reminder.due_at, last_surfaced_at=now)
    return Transition(shown, EventKind.ALERTED)
