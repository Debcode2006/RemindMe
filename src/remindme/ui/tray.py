"""The tray icon: click opens New Reminder; its menu adds View Reminders, Settings and Exit.

`app.py` connects the actions. See docs/ARCHITECTURE.md section 10.
"""

from PySide6.QtGui import QAction
from PySide6.QtWidgets import QMenu, QSystemTrayIcon, QWidget

from remindme.ui.icon import app_icon


class Tray(QSystemTrayIcon):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(app_icon(), parent)
        self.setToolTip("RemindMe")

        self.new_reminder_action = QAction("New Reminder")
        self.view_reminders_action = QAction("View Reminders")
        self.settings_action = QAction("Settings")
        self.exit_action = QAction("Exit")

        menu = QMenu(parent)
        menu.addAction(self.new_reminder_action)
        menu.addAction(self.view_reminders_action)
        menu.addSeparator()
        menu.addAction(self.settings_action)
        menu.addSeparator()
        menu.addAction(self.exit_action)
        self.setContextMenu(menu)

        self.activated.connect(self._on_activated)

    def set_overdue_count(self, count: int) -> None:
        self.setToolTip("RemindMe" if count == 0 else f"RemindMe — {count} overdue")

    def _on_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self.new_reminder_action.trigger()
