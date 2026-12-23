"""New Reminder window: type a sentence, or fill in the title and time directly.

The two input areas stay separate (D3). Interpreting a sentence only fills in the fields below
it; those fields are the one place where a reminder is confirmed. See docs/ARCHITECTURE.md
sections 9 and 10.
"""

from collections.abc import Callable
from datetime import datetime, timedelta

from PySide6.QtCore import QDateTime, Qt, QTimer, Signal
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import (
    QDateTimeEdit,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from remindme.domain.clock import Clock
from remindme.domain.errors import RuleViolation
from remindme.domain.rules_limits import MAX_TITLE_LENGTH
from remindme.domain.timeutil import local_to_instant
from remindme.services.reminder_service import ReminderService
from remindme.services.settings import SettingsService
from remindme.ui.formatting import format_when
from remindme.ui.window_utils import bring_to_front

CONFIRMATION_MS = 1200
MAX_SENTENCE_LENGTH = 1000


class NewReminderWindow(QWidget):
    """Create a reminder; Enter creates it, Esc hides the window."""

    created = Signal(int)  # the new reminder's id
    view_requested = Signal()

    def __init__(
        self,
        service: ReminderService,
        clock: Clock,
        settings: SettingsService,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self._service = service
        self._clock = clock
        self._settings = settings
        self._interpreted = ""  # the sentence the fields below were last filled from
        self.setWindowTitle("New Reminder")
        self.resize(440, 300)

        self._sentence = QLineEdit()
        self._sentence.setPlaceholderText("e.g. call mum tomorrow at 5 pm")
        self._sentence.setMaxLength(MAX_SENTENCE_LENGTH)
        self._sentence.returnPressed.connect(self.interpret)
        self._sentence.textEdited.connect(self._on_edited)
        interpret_btn = QPushButton("Fill in")
        interpret_btn.setAutoDefault(False)
        interpret_btn.clicked.connect(self.interpret)

        self._title = QLineEdit()
        self._title.setPlaceholderText("What do you want to be reminded about?")
        self._title.setMaxLength(MAX_TITLE_LENGTH)
        self._title.returnPressed.connect(self._on_create)
        self._title.textEdited.connect(self._on_edited)

        self._when = QDateTimeEdit()
        self._when.setCalendarPopup(True)
        self._when.setDisplayFormat("ddd d MMM yyyy, HH:mm")

        self._status = QLabel()
        self._status.setWordWrap(True)
        self._status.setTextFormat(Qt.TextFormat.PlainText)

        self._create = QPushButton("Create Reminder")
        self._create.setDefault(True)
        self._create.clicked.connect(self._on_create)

        view_btn = QPushButton("View Reminders")
        view_btn.setAutoDefault(False)
        view_btn.clicked.connect(self.view_requested)

        presets_row = QHBoxLayout()
        for label, make_time in self._presets():
            button = QPushButton(label)
            button.setAutoDefault(False)
            button.clicked.connect(lambda _checked=False, f=make_time: self._set_when(f()))
            presets_row.addWidget(button)

        sentence_row = QHBoxLayout()
        sentence_row.addWidget(self._sentence, 1)
        sentence_row.addWidget(interpret_btn)
        divider = QFrame()
        divider.setFrameShape(QFrame.Shape.HLine)
        divider.setFrameShadow(QFrame.Shadow.Sunken)
        buttons_row = QHBoxLayout()
        buttons_row.addWidget(view_btn)
        buttons_row.addStretch(1)
        buttons_row.addWidget(self._create)

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Describe it in a sentence"))
        layout.addLayout(sentence_row)
        layout.addWidget(divider)
        layout.addWidget(QLabel("Title"))
        layout.addWidget(self._title)
        layout.addWidget(QLabel("When"))
        layout.addWidget(self._when)
        layout.addLayout(presets_row)
        layout.addWidget(self._status)
        layout.addStretch(1)
        layout.addLayout(buttons_row)

        self._hide_timer = QTimer(self)  # runs while "Created" is shown
        self._hide_timer.setSingleShot(True)
        self._hide_timer.setInterval(CONFIRMATION_MS)
        self._hide_timer.timeout.connect(self.hide)

        self.reset()

    def _presets(self) -> list[tuple[str, Callable[[], datetime]]]:
        def in_minutes(minutes: int) -> Callable[[], datetime]:
            return lambda: self._now() + timedelta(minutes=minutes)

        def in_days(days: int) -> Callable[[], datetime]:
            return lambda: datetime.combine(
                self._now().date() + timedelta(days=days), self._settings.default_time
            )

        return [
            ("30 min", in_minutes(30)),
            ("1 hour", in_minutes(60)),
            ("2 hours", in_minutes(120)),
            ("Tomorrow", in_days(1)),
            ("Next week", in_days(7)),
        ]

    # -- showing -----------------------------------------------------------------------------

    def open(self) -> None:
        """Show and focus, starting afresh unless something is already being written."""
        if not self.isVisible() or self._hide_timer.isActive():
            self.reset()
        bring_to_front(self)
        self._sentence.setFocus()

    def reset(self) -> None:
        self._hide_timer.stop()
        self._interpreted = ""
        self._sentence.clear()
        self._title.clear()
        self._status.clear()
        self._set_when(self._now() + timedelta(hours=1))

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.hide()
            return
        super().keyPressEvent(event)

    # -- filling in and creating -------------------------------------------------------------

    def interpret(self) -> None:
        """Fill in the title and time from the sentence, saying what was understood."""
        text = self._sentence.text().strip()
        if not text or self._hide_timer.isActive():
            return
        from remindme.parsing.grammar import parse  # loaded on first use, to keep idle memory low

        result = parse(text, self._now(), self._settings.default_time)
        self._interpreted = text
        self._title.setText(result.title[:MAX_TITLE_LENGTH])
        notes = " ".join(result.warnings)
        if result.due is None:
            self._status.setText(notes)
            self._when.setFocus()
            return
        self._set_when(result.due)
        when = format_when(local_to_instant(result.due).instant, self._clock.now())
        self._status.setText(f"{when}. {notes}".strip() + "\nPress Enter to create it.")
        (self._create if result.title else self._title).setFocus()

    def _on_create(self) -> None:
        if self._hide_timer.isActive():
            return  # a second Enter while "Created" is showing must not create a duplicate
        if self._sentence.text().strip() != self._interpreted:
            self.interpret()  # show what the sentence means before saving anything
            return
        local = self._when.dateTime().toPython().replace(second=0, microsecond=0)
        try:
            reminder = self._service.create(self._title.text(), local_to_instant(local).instant)
        except RuleViolation as exc:
            self._status.setText(str(exc))
            return
        when = format_when(reminder.due_at, self._clock.now())
        self._status.setText(f"Created “{reminder.title}” for {when}.")
        self._hide_timer.start()
        self.created.emit(reminder.id)

    def _on_edited(self, text: str) -> None:
        """Typing straight after creating means another reminder: keep the window open."""
        if self._hide_timer.isActive():
            field = self.sender()
            self.reset()
            field.setText(text)

    def _now(self) -> datetime:
        return datetime.fromtimestamp(self._clock.now())

    def _set_when(self, when: datetime) -> None:
        self._when.setDateTime(QDateTime(when.replace(second=0, microsecond=0)))
