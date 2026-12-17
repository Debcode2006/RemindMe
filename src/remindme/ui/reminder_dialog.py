"""A small modal dialog asking for a date and time, optionally with a title (Edit, Reopen, Pick).

The caller runs `exec()`; nothing here touches the service. See docs/ARCHITECTURE.md section 10.
"""

from PySide6.QtCore import QDateTime
from PySide6.QtWidgets import (
    QDateTimeEdit,
    QDialog,
    QDialogButtonBox,
    QLabel,
    QLineEdit,
    QVBoxLayout,
    QWidget,
)

from remindme.domain.rules_limits import MAX_TITLE_LENGTH
from remindme.domain.timeutil import local_to_instant


class ReminderDialog(QDialog):
    """Asks for a due time; with `title` given, also lets the user edit the title."""

    def __init__(
        self,
        caption: str,
        due_at: int,
        title: str | None = None,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.setWindowTitle(caption)
        layout = QVBoxLayout(self)

        self._title: QLineEdit | None = None
        if title is not None:
            self._title = QLineEdit(title)
            self._title.setMaxLength(MAX_TITLE_LENGTH)
            layout.addWidget(QLabel("Title"))
            layout.addWidget(self._title)

        self._when = QDateTimeEdit(QDateTime.fromSecsSinceEpoch(due_at - due_at % 60))
        self._when.setCalendarPopup(True)
        self._when.setDisplayFormat("ddd d MMM yyyy, HH:mm")
        layout.addWidget(QLabel("When"))
        layout.addWidget(self._when)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def title(self) -> str | None:
        return None if self._title is None else self._title.text()

    def due_at(self) -> int:
        local = self._when.dateTime().toPython().replace(second=0, microsecond=0)
        return local_to_instant(local).instant

    def set_due_at(self, instant: int) -> None:
        self._when.setDateTime(QDateTime.fromSecsSinceEpoch(instant))


def ask_due_at(parent: QWidget | None, caption: str, initial: int) -> int | None:
    """Run the dialog for a time only. Returns the chosen instant, or None if cancelled."""
    dialog = ReminderDialog(caption, initial, parent=parent)
    return dialog.due_at() if dialog.exec() == QDialog.DialogCode.Accepted else None


def ask_title_and_due_at(
    parent: QWidget | None, caption: str, title: str, due_at: int
) -> tuple[str, int] | None:
    """Run the dialog for a title and a time. Returns both, or None if cancelled."""
    dialog = ReminderDialog(caption, due_at, title=title, parent=parent)
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    return dialog.title() or "", dialog.due_at()
