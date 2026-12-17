"""New Reminder window: the fast-capture structured entry point.

Natural-language entry is wired in at M5; for now this is the structured fields only. See
docs/ARCHITECTURE.md section 10.
"""

from PySide6.QtCore import QDate, QDateTime, Qt, QTime, QTimer, Signal
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import (
    QDateTimeEdit,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from remindme.domain.errors import RuleViolation
from remindme.domain.rules_limits import MAX_TITLE_LENGTH
from remindme.domain.timeutil import local_to_instant
from remindme.services.reminder_service import ReminderService

CONFIRMATION_MS = 1200

PRESETS = [
    ("+15 min", lambda: QDateTime.currentDateTime().addSecs(15 * 60)),
    ("+1 hour", lambda: QDateTime.currentDateTime().addSecs(3600)),
    ("Tomorrow 9:00", lambda: QDateTime(QDate.currentDate().addDays(1), QTime(9, 0))),
]


class NewReminderWindow(QWidget):
    """Create a reminder; Enter creates it, Esc hides the window."""

    created = Signal(int)  # the new reminder's id
    view_requested = Signal()

    def __init__(self, service: ReminderService, parent: QWidget | None = None):
        super().__init__(parent)
        self._service = service
        self.setWindowTitle("New Reminder")
        self.resize(380, 170)

        self._title = QLineEdit()
        self._title.setPlaceholderText("What do you want to be reminded about?")
        self._title.setMaxLength(MAX_TITLE_LENGTH)
        self._title.returnPressed.connect(self._on_create)

        self._when = QDateTimeEdit()
        self._when.setCalendarPopup(True)
        self._when.setDisplayFormat("ddd d MMM yyyy, HH:mm")

        self._status = QLabel()
        self._status.setWordWrap(True)

        create_btn = QPushButton("Create Reminder")
        create_btn.setDefault(True)
        create_btn.clicked.connect(self._on_create)

        view_btn = QPushButton("View Reminders")
        view_btn.setAutoDefault(False)
        view_btn.clicked.connect(self.view_requested)

        presets_row = QHBoxLayout()
        for label, make_datetime in PRESETS:
            button = QPushButton(label)
            button.clicked.connect(
                lambda _checked=False, f=make_datetime: self._when.setDateTime(f())
            )
            presets_row.addWidget(button)

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Title"))
        layout.addWidget(self._title)
        layout.addWidget(QLabel("When"))
        layout.addWidget(self._when)
        layout.addLayout(presets_row)
        layout.addWidget(self._status)
        buttons_row = QHBoxLayout()
        buttons_row.addWidget(view_btn)
        buttons_row.addStretch(1)
        buttons_row.addWidget(create_btn)
        layout.addLayout(buttons_row)

        self.reset()

    def reset(self) -> None:
        self._title.clear()
        self._status.clear()
        self._when.setDateTime(QDateTime.currentDateTime().addSecs(3600))

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.reset()
        self._title.setFocus()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.hide()
            return
        super().keyPressEvent(event)

    def _on_create(self) -> None:
        resolution = local_to_instant(self._when.dateTime().toPython())
        try:
            reminder = self._service.create(self._title.text(), resolution.instant)
        except RuleViolation as exc:
            self._status.setText(str(exc))
            return
        self._status.setText(f"Created “{reminder.title}”.")
        self.created.emit(reminder.id)
        QTimer.singleShot(CONFIRMATION_MS, self.hide)
