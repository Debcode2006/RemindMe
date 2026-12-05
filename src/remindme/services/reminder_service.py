"""Application use cases for reminders: the only writer of reminder data.

Each change is validated by the domain rules, then saved together with its history event in a
single transaction. `changed(kind, reminder_id)` is emitted only after the transaction commits.
"""

from PySide6.QtCore import QObject, Signal

from remindme.domain import rules
from remindme.domain.clock import Clock
from remindme.domain.errors import ReminderNotFound
from remindme.domain.models import EventKind, Reminder, ReminderDraft, Transition
from remindme.storage.repository import ReminderRepository

PURGE_AFTER_SECONDS = 30 * 24 * 3600


class ReminderService(QObject):
    changed = Signal(str, int)  # (EventKind value, reminder id)

    def __init__(self, repo: ReminderRepository, clock: Clock, parent: QObject | None = None):
        super().__init__(parent)
        self._repo = repo
        self._clock = clock

    # -- commands -------------------------------------------------------------------------

    def create(self, title: str, due_at: int) -> Reminder:
        now = self._clock.now()
        draft = rules.validate_draft(ReminderDraft(title, due_at), now)
        with self._repo.transaction():
            reminder = self._repo.add(draft.title, draft.due_at, now)
            self._repo.add_event(reminder.id, EventKind.CREATED, now, None, reminder.due_at)
        self.changed.emit(EventKind.CREATED.value, reminder.id)
        return reminder

    def update(
        self, reminder_id: int, title: str | None = None, due_at: int | None = None
    ) -> Reminder:
        return self._apply(reminder_id, lambda r, now: rules.edit(r, now, title, due_at))

    def reschedule(self, reminder_id: int, due_at: int) -> Reminder:
        return self._apply(reminder_id, lambda r, now: rules.reschedule(r, due_at, now))

    def snooze(self, reminder_id: int, seconds: int) -> Reminder:
        """Reschedule to `seconds` from now."""
        return self._apply(
            reminder_id, lambda r, now: rules.reschedule(r, now + seconds, now, snooze=True)
        )

    def complete(self, reminder_id: int) -> Reminder:
        return self._apply(reminder_id, rules.complete)

    def reopen(self, reminder_id: int, due_at: int) -> Reminder:
        return self._apply(reminder_id, lambda r, now: rules.reopen(r, due_at, now))

    def delete(self, reminder_id: int) -> Reminder:
        return self._apply(reminder_id, rules.delete)

    def restore(self, reminder_id: int) -> Reminder:
        """Undo a delete."""
        return self._apply(reminder_id, rules.restore)

    def mark_alerted(self, reminder_id: int) -> Reminder:
        """Record that the alert for the current due time was shown."""
        return self._apply(reminder_id, rules.mark_alerted)

    def purge_deleted(self) -> int:
        """Permanently remove reminders deleted more than 30 days ago."""
        with self._repo.transaction():
            return self._repo.purge_deleted(self._clock.now() - PURGE_AFTER_SECONDS)

    # -- queries --------------------------------------------------------------------------

    def get(self, reminder_id: int) -> Reminder:
        reminder = self._repo.get(reminder_id)
        if reminder is None:
            raise ReminderNotFound(reminder_id)
        return reminder

    def list_upcoming(self) -> list[Reminder]:
        return self._repo.list_upcoming(self._clock.now())

    def list_overdue(self) -> list[Reminder]:
        return self._repo.pending_due(self._clock.now())

    def list_completed(self, limit: int = 200, offset: int = 0) -> list[Reminder]:
        return self._repo.list_completed(limit, offset)

    # -- internals ------------------------------------------------------------------------

    def _apply(self, reminder_id: int, action) -> Reminder:
        now = self._clock.now()
        with self._repo.transaction():
            current = self._repo.get(reminder_id)
            if current is None:
                raise ReminderNotFound(reminder_id)
            transition: Transition = action(current, now)
            self._repo.save(transition.reminder)
            self._repo.add_event(
                reminder_id, transition.event, now, transition.old_due_at, transition.new_due_at
            )
        self.changed.emit(transition.event.value, reminder_id)
        return transition.reminder
