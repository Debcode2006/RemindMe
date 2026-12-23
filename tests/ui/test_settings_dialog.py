from datetime import time

import pytest
from PySide6.QtCore import QTime

from remindme.services.settings import SettingsService
from remindme.storage.repository import SettingsRepository
from remindme.ui.settings_dialog import SettingsDialog


@pytest.fixture
def windows():
    """What the dialog asked Windows for."""
    return {"hotkeys": [], "startup": False, "accept_hotkey": True}


@pytest.fixture
def dialog(qapp, db, windows):
    def change_hotkey(spec):
        windows["hotkeys"].append(spec)
        return windows["accept_hotkey"]

    d = SettingsDialog(
        SettingsService(SettingsRepository(db)),
        change_hotkey,
        lambda: windows["startup"],
        lambda on: windows.update(startup=on),
    )
    d.open_settings()
    yield d
    d.reject()
    d.deleteLater()


def test_save_applies_every_setting(dialog, windows):
    assert dialog.modifiers["ctrl"].isChecked() and dialog.key.currentText() == "R"
    dialog.modifiers["alt"].setChecked(False)
    dialog.key.setCurrentText("F2")
    dialog.startup.setChecked(True)
    dialog.default_time.setTime(QTime(7, 30))
    dialog.save()
    assert windows["hotkeys"] == ["ctrl+f2"]
    assert windows["startup"] is True
    assert dialog._settings.default_time == time(7, 30)
    assert not dialog.isVisible()


def test_a_taken_hotkey_keeps_the_dialog_open(dialog, windows):
    windows["accept_hotkey"] = False
    dialog.save()
    assert dialog.isVisible()
    assert "already uses" in dialog.message.text()


def test_a_hotkey_without_a_real_modifier_is_refused(dialog, windows):
    for name in ("ctrl", "alt"):
        dialog.modifiers[name].setChecked(False)
    dialog.modifiers["shift"].setChecked(True)
    dialog.save()
    assert windows["hotkeys"] == []
