"""Settings: the global hotkey, starting with Windows, and the default time.

The hotkey and startup entry belong to Windows, so they are changed through functions passed in
by `app.py`; this dialog only collects the values. See docs/ARCHITECTURE.md section 10.
"""

from collections.abc import Callable

from PySide6.QtCore import QTime
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QTimeEdit,
    QVBoxLayout,
    QWidget,
)

from remindme.services.settings import SettingsService
from remindme.ui.window_utils import bring_to_front

MODIFIERS = ["ctrl", "alt", "shift", "win"]
KEYS = [*"ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789", *(f"F{n}" for n in range(1, 13))]


class SettingsDialog(QDialog):
    def __init__(
        self,
        settings: SettingsService,
        change_hotkey: Callable[[str], bool],
        is_startup_enabled: Callable[[], bool],
        set_startup_enabled: Callable[[bool], None],
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.setWindowTitle("RemindMe Settings")
        self._settings = settings
        self._change_hotkey = change_hotkey
        self._is_startup_enabled = is_startup_enabled
        self._set_startup_enabled = set_startup_enabled

        self.modifiers = {name: QCheckBox(name.capitalize()) for name in MODIFIERS}
        self.key = QComboBox()
        self.key.addItems(KEYS)
        hotkey_row = QHBoxLayout()
        for box in self.modifiers.values():
            hotkey_row.addWidget(box)
        hotkey_row.addWidget(self.key)

        self.startup = QCheckBox("Start RemindMe when I sign in to Windows")
        self.default_time = QTimeEdit()
        self.default_time.setDisplayFormat("HH:mm")

        form = QFormLayout()
        form.addRow("New Reminder hotkey", hotkey_row)
        form.addRow("Time when only a date is given", self.default_time)
        form.addRow(self.startup)

        self.message = QLabel()
        self.message.setWordWrap(True)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.save)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(self.message)
        layout.addWidget(buttons)

    def open_settings(self) -> None:
        if not self.isVisible():
            self.load()
        bring_to_front(self)

    def load(self) -> None:
        *modifiers, key = self._settings.hotkey.split("+")
        for name, box in self.modifiers.items():
            box.setChecked(name in modifiers)
        self.key.setCurrentText(key.upper())
        self.startup.setChecked(self._is_startup_enabled())
        value = self._settings.default_time
        self.default_time.setTime(QTime(value.hour, value.minute))
        self.message.clear()

    def save(self) -> None:
        chosen = [name for name, box in self.modifiers.items() if box.isChecked()]
        if not set(chosen) - {"shift"}:  # Shift+R alone would swallow a capital R everywhere
            self.message.setText("The hotkey needs Ctrl, Alt or Win.")
            return
        spec = "+".join([*chosen, self.key.currentText().lower()])
        if not self._change_hotkey(spec):
            self.message.setText("Another application already uses that hotkey. Choose another.")
            return
        self._settings.default_time = self.default_time.time().toPython()
        try:
            self._set_startup_enabled(self.startup.isChecked())
        except OSError:
            self.message.setText("Windows did not allow the startup setting to be changed.")
            return
        self.accept()
