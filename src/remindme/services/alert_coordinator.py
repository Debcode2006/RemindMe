"""Decides when due reminders are presented, and records that they were.

`Scheduler.due` feeds `present()`. While the screen is locked nothing is shown or recorded: the
reminders stay "fresh", so the evaluation that follows the unlock event presents them. Once the
presenter (the alert window) has shown them, each is marked alerted. Recording happens after
showing, so a crash in between repeats an alert rather than losing one (at-least-once, D18).
See docs/ARCHITECTURE.md section 7.
"""

import logging
from collections.abc import Callable
from typing import Protocol

from PySide6.QtCore import QObject, Signal

from remindme.domain.errors import ReminderNotFound, RuleViolation
from remindme.domain.models import Reminder
from remindme.services.reminder_service import ReminderService

logger = logging.getLogger(__name__)


class AlertPresenter(Protocol):
    def present(self, reminders: list[Reminder]) -> None:
        """Show (or merge into an open) alert window. Raising means nothing was shown."""
        ...


class AlertCoordinator(QObject):
    attention = Signal(list)  # list[Reminder] just presented: drives the tray balloon
    overdue_count_changed = Signal(int)

    def __init__(
        self,
        service: ReminderService,
        presenter: AlertPresenter,
        is_screen_locked: Callable[[], bool] = lambda: False,
        parent: QObject | None = None,
    ):
        super().__init__(parent)
        self._service = service
        self._presenter = presenter
        self._is_screen_locked = is_screen_locked

    def present(self, reminders: list[Reminder]) -> None:
        if not reminders:
            return
        try:
            if self._is_screen_locked():
                logger.info("deferring %d alert(s) until the screen is unlocked", len(reminders))
                return
            try:
                self._presenter.present(reminders)
            except Exception:
                logger.exception("alert window failed to show; will retry on the next evaluation")
                return
            for reminder in reminders:
                self._record_shown(reminder.id)
            self.attention.emit(reminders)
        finally:
            self.refresh_overdue_count()

    def refresh_overdue_count(self) -> None:
        try:
            count = len(self._service.list_overdue())
        except Exception:
            logger.exception("could not count overdue reminders")
            return
        self.overdue_count_changed.emit(count)

    def _record_shown(self, reminder_id: int) -> None:
        try:
            self._service.mark_alerted(reminder_id)
        except (RuleViolation, ReminderNotFound):
            # Acted on (done, deleted) between evaluation and display: nothing left to record.
            logger.info("reminder %d changed before its alert could be recorded", reminder_id)
