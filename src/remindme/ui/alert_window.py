"""The Alert / Recovery window: one consolidated list of due and missed reminders.

Each row shows the title, the scheduled time and how overdue it is, with exactly two actions:
Done and Reschedule (whose menu holds the Snooze presets). New reminders are merged into an
open window rather than opening another. The window stays on top but does not take keyboard
focus, and no button is a default, so in-progress typing elsewhere cannot trigger an action.
Closing it without acting leaves everything pending. See docs/ARCHITECTURE.md section 7.
"""

import logging

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from remindme.domain.clock import Clock
from remindme.domain.errors import ReminderNotFound, RuleViolation
from remindme.domain.models import Reminder, Status
from remindme.services.reminder_service import ReminderService
from remindme.ui.formatting import describe_overdue, format_when
from remindme.ui.reminder_dialog import ask_due_at
from remindme.ui.reschedule_menu import PickDueAt, RescheduleMenu
from remindme.ui.window_utils import bring_to_front

logger = logging.getLogger(__name__)

REFRESH_MS = 30_000  # keeps "N min overdue" current while the window is open
ROW_HEIGHT = 76
MAX_HEIGHT = 520


def _button(text: str) -> QPushButton:
    button = QPushButton(text)
    button.setAutoDefault(False)  # a stray Enter must never act on a reminder
    button.setDefault(False)
    return button


class AlertRow(QFrame):
    def __init__(self, reminder: Reminder, window: "AlertWindow"):
        super().__init__()
        self.reminder_id = reminder.id
        self.setFrameShape(QFrame.Shape.StyledPanel)

        self.title_label = QLabel()
        self.title_label.setWordWrap(True)
        self.title_label.setTextFormat(Qt.TextFormat.PlainText)
        font = self.title_label.font()
        font.setBold(True)
        self.title_label.setFont(font)
        self.detail_label = QLabel()

        self.done_button = _button("Done")
        self.done_button.clicked.connect(lambda: window.complete(self.reminder_id))
        self.reschedule_button = _button("Reschedule")
        self.reschedule_menu = RescheduleMenu(window.clock, window, window.pick)
        self.reschedule_menu.snoozed.connect(lambda s: window.snooze(self.reminder_id, s))
        self.reschedule_menu.rescheduled.connect(lambda t: window.reschedule(self.reminder_id, t))
        self.reschedule_button.setMenu(self.reschedule_menu)

        text = QVBoxLayout()
        text.addWidget(self.title_label)
        text.addWidget(self.detail_label)
        layout = QHBoxLayout(self)
        layout.addLayout(text, 1)
        layout.addWidget(self.done_button)
        layout.addWidget(self.reschedule_button)

        self.update_from(reminder, window.clock.now())

    def update_from(self, reminder: Reminder, now: int) -> None:
        self.title_label.setText(reminder.title)
        when = format_when(reminder.due_at, now)
        self.detail_label.setText(f"{when} · {describe_overdue(now - reminder.due_at)}")


class AlertWindow(QWidget):
    def __init__(
        self,
        service: ReminderService,
        clock: Clock,
        parent: QWidget | None = None,
        pick: PickDueAt = ask_due_at,
    ):
        super().__init__(parent, Qt.WindowType.Window | Qt.WindowType.WindowStaysOnTopHint)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setWindowTitle("RemindMe")
        self._service = service
        self.clock = clock
        self.pick = pick
        self._rows: dict[int, AlertRow] = {}
        self._sized_for = -1

        self._heading = QLabel()
        font = self._heading.font()
        font.setPointSize(font.pointSize() + 2)
        self._heading.setFont(font)

        self._list = QVBoxLayout()
        self._list.addStretch(1)
        container = QWidget()
        container.setLayout(self._list)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(container)

        self._message = QLabel()
        self._message.setWordWrap(True)

        self.done_all_button = _button("Done all")
        self.done_all_button.clicked.connect(self.complete_all)
        self.reschedule_all_button = _button("Reschedule all")
        self.reschedule_all_menu = RescheduleMenu(clock, self, pick)
        self.reschedule_all_menu.snoozed.connect(self.snooze_all)
        self.reschedule_all_menu.rescheduled.connect(self.reschedule_all)
        self.reschedule_all_button.setMenu(self.reschedule_all_menu)
        bulk = QHBoxLayout()
        bulk.addStretch(1)
        bulk.addWidget(self.done_all_button)
        bulk.addWidget(self.reschedule_all_button)

        layout = QVBoxLayout(self)
        layout.addWidget(self._heading)
        layout.addWidget(scroll, 1)
        layout.addWidget(self._message)
        layout.addLayout(bulk)

        self._refresh_timer = QTimer(self)
        self._refresh_timer.setInterval(REFRESH_MS)
        self._refresh_timer.timeout.connect(self.refresh)

        service.changed.connect(self._on_changed)

    # -- presenting --------------------------------------------------------------------------

    def present(self, reminders: list[Reminder]) -> None:
        """Add reminders not already listed, then show on top without taking focus."""
        for reminder in reminders:
            if reminder.id in self._rows:
                continue
            row = AlertRow(reminder, self)
            self._rows[reminder.id] = row
            self._list.insertWidget(self._list.count() - 1, row)
        self._message.clear()
        self.refresh()
        if not self.isVisible() or self.isMinimized():
            self.showNormal()
        self.raise_()
        QApplication.alert(self)  # flash the taskbar button
        self._refresh_timer.start()

    def bring_to_front(self) -> None:
        """The user asked for the window (e.g. clicked the tray balloon): focus is fine now."""
        if not self._rows:
            return
        bring_to_front(self)

    def reminder_ids(self) -> list[int]:
        return list(self._rows)

    def refresh(self) -> None:
        for reminder_id in list(self._rows):
            self._sync(reminder_id)
        self._update_heading()

    # -- actions -----------------------------------------------------------------------------

    def complete(self, reminder_id: int) -> None:
        self._act(lambda: self._service.complete(reminder_id))

    def snooze(self, reminder_id: int, seconds: int) -> None:
        self._act(lambda: self._service.snooze(reminder_id, seconds))

    def reschedule(self, reminder_id: int, due_at: int) -> None:
        self._act(lambda: self._service.reschedule(reminder_id, due_at))

    def complete_all(self) -> None:
        for reminder_id in list(self._rows):
            self.complete(reminder_id)

    def snooze_all(self, seconds: int) -> None:
        for reminder_id in list(self._rows):
            self.snooze(reminder_id, seconds)

    def reschedule_all(self, due_at: int) -> None:
        for reminder_id in list(self._rows):
            self.reschedule(reminder_id, due_at)

    def _act(self, action) -> None:
        try:
            action()
        except (RuleViolation, ReminderNotFound) as exc:
            self._message.setText(str(exc))
        # Row updates arrive through `changed`, whichever window made the change.

    # -- keeping rows in step with the data --------------------------------------------------

    def _on_changed(self, _kind: str, reminder_id: int) -> None:
        if reminder_id in self._rows:
            self._sync(reminder_id)
            self._update_heading()

    def _sync(self, reminder_id: int) -> None:
        """Drop a row once its reminder is no longer pending and overdue; else refresh it."""
        now = self.clock.now()
        try:
            reminder = self._service.get(reminder_id)
        except ReminderNotFound:
            reminder = None
        if reminder is None or reminder.status is not Status.PENDING or reminder.due_at > now:
            self._remove(reminder_id)
        else:
            self._rows[reminder_id].update_from(reminder, now)

    def _remove(self, reminder_id: int) -> None:
        row = self._rows.pop(reminder_id)
        self._list.removeWidget(row)
        row.deleteLater()
        if not self._rows:
            self._refresh_timer.stop()
            self.hide()

    def _update_heading(self) -> None:
        count = len(self._rows)
        self._heading.setText("1 reminder due" if count == 1 else f"{count} reminders due")
        multiple = count > 1
        self.done_all_button.setVisible(multiple)
        self.reschedule_all_button.setVisible(multiple)
        if count != self._sized_for:  # leave a size the user chose alone between changes
            self._sized_for = count
            self.resize(460, min(110 + ROW_HEIGHT * max(count, 1), MAX_HEIGHT))

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.hide()  # same as closing: everything stays pending and overdue
            return
        super().keyPressEvent(event)
