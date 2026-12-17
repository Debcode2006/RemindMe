"""Wires every long-lived piece together. See docs/ARCHITECTURE.md section 2.

`App` owns the objects; `main()` is the thin CLI entry point: it elects the single instance,
forwards to it if one is already running, and otherwise builds and runs `App`.
"""

import logging
import sys
from pathlib import Path

from PySide6.QtWidgets import QApplication, QSystemTrayIcon, QWidget

from remindme.domain.clock import SystemClock
from remindme.domain.models import EventKind, Reminder
from remindme.platform_win.desktop import is_screen_locked
from remindme.platform_win.hotkey import HotkeyManager
from remindme.platform_win.native_event_router import NativeEventRouter
from remindme.platform_win.single_instance import SingleInstance, send_command
from remindme.platform_win.system_event_source import SystemEventSource
from remindme.services.alert_coordinator import AlertCoordinator
from remindme.services.reminder_service import ReminderService
from remindme.services.scheduler import Scheduler
from remindme.services.scheduler_core import Reason, SchedulerCore
from remindme.storage.database import default_data_dir, open_database
from remindme.storage.repository import ReminderRepository
from remindme.ui.alert_window import AlertWindow
from remindme.ui.new_reminder import NewReminderWindow
from remindme.ui.tray import Tray
from remindme.ui.view_reminders import ViewRemindersWindow

logger = logging.getLogger(__name__)

DEFAULT_HOTKEY = "ctrl+alt+r"
LOCK_FILE_NAME = "remindme.lock"
BALLOON_MS = 8000

# One launch argument maps to one single-instance command; see platform_win/single_instance.py.
_ARG_COMMANDS = {"--new": "show-new", "--view": "show-view", "--quit": "quit"}


class App:
    """Owns every long-lived object. Call `start()` once, after construction."""

    def __init__(self, single_instance: SingleInstance, data_dir: Path | None = None):
        # A tray app: closing its last visible window must not exit it (Qt's default does).
        QApplication.instance().setQuitOnLastWindowClosed(False)
        self.clock = SystemClock()
        self.db = open_database(data_dir or default_data_dir())
        self.repo = ReminderRepository(self.db)
        self.reminder_service = ReminderService(self.repo, self.clock)

        self.message_window = QWidget()
        self.message_window.setWindowTitle("RemindMe (background)")
        hwnd = int(self.message_window.winId())

        self.router = NativeEventRouter()
        QApplication.instance().installNativeEventFilter(self.router)

        self.system_events = SystemEventSource(hwnd, self.router)
        self.hotkey = HotkeyManager(hwnd, self.router)

        self.scheduler_core = SchedulerCore(self.repo)
        self.scheduler = Scheduler(self.scheduler_core, self.clock)

        self.new_reminder_window = NewReminderWindow(self.reminder_service)
        self.alert_window = AlertWindow(self.reminder_service, self.clock)
        self._view_window: ViewRemindersWindow | None = None  # built on first use
        self.tray = Tray()

        self.alerts = AlertCoordinator(self.reminder_service, self.alert_window, is_screen_locked)
        self._reported_scheduler_failure = False

        self.single_instance = single_instance

        self._wire()

    def _wire(self) -> None:
        self.hotkey.triggered.connect(self.show_new_reminder)
        self.hotkey.registration_failed.connect(self._on_hotkey_registration_failed)

        self.tray.new_reminder_action.triggered.connect(self.show_new_reminder)
        self.tray.view_reminders_action.triggered.connect(self.show_view_reminders)
        self.tray.exit_action.triggered.connect(self.quit)
        self.tray.messageClicked.connect(self.alert_window.bring_to_front)
        self.new_reminder_window.view_requested.connect(self.show_view_reminders)

        self.scheduler.due.connect(self.alerts.present)
        self.scheduler.evaluation_failed.connect(self._on_scheduler_failed)
        self.alerts.attention.connect(self._show_balloon)
        self.alerts.overdue_count_changed.connect(self.tray.set_overdue_count)

        self.reminder_service.changed.connect(self._on_reminder_changed)
        self.system_events.resumed.connect(lambda: self.scheduler.notify(Reason.RESUME))
        self.system_events.unlocked.connect(lambda: self.scheduler.notify(Reason.UNLOCK))
        self.system_events.time_changed.connect(lambda: self.scheduler.notify(Reason.CLOCK))

        self.single_instance.command_received.connect(self._on_command)

    def _on_reminder_changed(self, kind: str, _reminder_id: int) -> None:
        # Recording an alert is not a user change: re-evaluating for it would find nothing new.
        if kind != EventKind.ALERTED:
            self.scheduler.notify(Reason.MUTATION)
        self.alerts.refresh_overdue_count()

    def _show_balloon(self, reminders: list[Reminder]) -> None:
        """The supplementary attention aid (FR-42); the alert window does not depend on it."""
        text = reminders[0].title if len(reminders) == 1 else f"{len(reminders)} reminders due"
        self.tray.showMessage("Reminder", text, QSystemTrayIcon.MessageIcon.Information, BALLOON_MS)

    def _on_scheduler_failed(self, _reason: str) -> None:
        if self._reported_scheduler_failure:
            return  # shown once; the scheduler keeps retrying on every tick
        self._reported_scheduler_failure = True
        self.tray.showMessage(
            "RemindMe",
            "Could not check for due reminders. Retrying every minute.",
            QSystemTrayIcon.MessageIcon.Warning,
            BALLOON_MS,
        )

    def _on_hotkey_registration_failed(self, message: str) -> None:
        self.tray.showMessage("RemindMe", message, QSystemTrayIcon.MessageIcon.Warning, 4000)

    def _on_command(self, command: str) -> None:
        if command == "show-new":
            self.show_new_reminder()
        elif command == "show-view":
            self.show_view_reminders()
        elif command == "quit":
            self.quit()

    def show_new_reminder(self) -> None:
        self.new_reminder_window.show()
        self.new_reminder_window.raise_()
        self.new_reminder_window.activateWindow()

    @property
    def view_window(self) -> ViewRemindersWindow:
        if self._view_window is None:
            self._view_window = ViewRemindersWindow(self.reminder_service, self.clock)
        return self._view_window

    def show_view_reminders(self) -> None:
        self.view_window.open()

    def start(self) -> None:
        self.hotkey.register(DEFAULT_HOTKEY)
        self.tray.show()
        self.alerts.refresh_overdue_count()
        self.scheduler.start()

    def quit(self) -> None:
        self.hotkey.unregister()
        QApplication.instance().quit()


def _command_for(args: list[str]) -> str | None:
    """The single-instance command one launch argument asks for, if any."""
    for arg in args:
        if arg in _ARG_COMMANDS:
            return _ARG_COMMANDS[arg]
    return None


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    command = _command_for(args)

    qt_app = QApplication(sys.argv[:1])
    instance = SingleInstance(default_data_dir() / LOCK_FILE_NAME)
    if instance.try_become_primary():
        app = App(instance)
        app.start()
        if command == "show-view":
            app.show_view_reminders()
        elif "--background" not in args:
            app.show_new_reminder()
        return qt_app.exec()

    if send_command(command or "show-new"):
        return 0
    logger.error("another instance should be running but could not be reached")
    return 1
