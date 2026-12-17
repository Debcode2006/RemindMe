"""The Reschedule menu: Snooze presets measured from now, plus "Pick date and time…".

Snooze is only the label of the quick presets inside Reschedule (D7). The menu emits what was
chosen; the window that owns it calls the service. See docs/ARCHITECTURE.md section 7.
"""

from collections.abc import Callable

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QMenu, QWidget

from remindme.domain.clock import Clock
from remindme.domain.timeutil import next_day_at
from remindme.ui.reminder_dialog import ask_due_at

SNOOZE_PRESETS = [("10 minutes", 10 * 60), ("1 hour", 3600), ("3 hours", 3 * 3600)]
MORNING_HOUR = 9

# (parent, caption, initial instant) -> chosen instant, or None when cancelled
PickDueAt = Callable[[QWidget | None, str, int], int | None]


class RescheduleMenu(QMenu):
    snoozed = Signal(int)  # seconds from now
    rescheduled = Signal(int)  # absolute instant

    def __init__(self, clock: Clock, parent: QWidget | None = None, pick: PickDueAt = ask_due_at):
        super().__init__(parent)
        self._clock = clock
        self._pick = pick

        for label, seconds in SNOOZE_PRESETS:
            action = self.addAction(f"Snooze {label}")
            action.triggered.connect(lambda _checked=False, s=seconds: self.snoozed.emit(s))
        tomorrow = self.addAction(f"Tomorrow {MORNING_HOUR:02d}:00")
        tomorrow.triggered.connect(self._on_tomorrow)
        self.addSeparator()
        self.pick_action = self.addAction("Pick date and time…")
        self.pick_action.triggered.connect(self._on_pick)

    def _on_tomorrow(self) -> None:
        self.rescheduled.emit(next_day_at(self._clock.now(), MORNING_HOUR))

    def _on_pick(self) -> None:
        chosen = self._pick(self.parentWidget(), "Reschedule", self._clock.now() + 3600)
        if chosen is not None:
            self.rescheduled.emit(chosen)
