import pytest
from PySide6.QtWidgets import QSystemTrayIcon

from remindme.ui.tray import Tray


@pytest.fixture
def tray(qapp):
    t = Tray()
    yield t
    t.deleteLater()


def test_menu_has_the_expected_actions_in_order(tray):
    labels = [a.text() for a in tray.contextMenu().actions() if not a.isSeparator()]
    assert labels == ["New Reminder", "View Reminders", "Settings", "Exit"]


def test_left_click_triggers_new_reminder(tray):
    fired = []
    tray.new_reminder_action.triggered.connect(lambda: fired.append(True))
    tray._on_activated(QSystemTrayIcon.ActivationReason.Trigger)
    assert fired == [True]


def test_other_activation_reasons_do_not_trigger_new_reminder(tray):
    fired = []
    tray.new_reminder_action.triggered.connect(lambda: fired.append(True))
    tray._on_activated(QSystemTrayIcon.ActivationReason.Context)
    assert fired == []


def test_tooltip_reflects_the_overdue_count(tray):
    assert tray.toolTip() == "RemindMe"
    tray.set_overdue_count(3)
    assert tray.toolTip() == "RemindMe — 3 overdue"
    tray.set_overdue_count(0)
    assert tray.toolTip() == "RemindMe"
