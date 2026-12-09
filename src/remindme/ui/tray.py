"""The tray icon: click opens New Reminder; its menu adds View Reminders, Settings and Exit.

Settings and View Reminders are wired in once those windows exist (M4, M6); their actions are
accepted here now so the menu shape is stable. See docs/ARCHITECTURE.md section 10.
"""

from PySide6.QtGui import QAction, QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QMenu, QSystemTrayIcon, QWidget


def _default_icon() -> QIcon:
    pixmap = QPixmap(32, 32)
    pixmap.fill(QColor(0, 0, 0, 0))
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setBrush(QColor("#2d7ff9"))
    painter.setPen(QColor(0, 0, 0, 0))
    painter.drawEllipse(2, 2, 28, 28)
    painter.end()
    return QIcon(pixmap)


class Tray(QSystemTrayIcon):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(_default_icon(), parent)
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
