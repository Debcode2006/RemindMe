"""Typed access to the `settings` table. A missing or unreadable value falls back to its default.

"Start with Windows" is not here: the registry entry itself is the setting, so the installer and
the Settings dialog can never disagree. See docs/ARCHITECTURE.md section 11.
"""

from datetime import time

from remindme.storage.repository import SettingsRepository

DEFAULT_HOTKEY = "ctrl+alt+r"
DEFAULT_TIME = time(9, 0)


class SettingsService:
    def __init__(self, repo: SettingsRepository):
        self._repo = repo

    @property
    def hotkey(self) -> str:
        return self._repo.get("hotkey") or DEFAULT_HOTKEY

    @hotkey.setter
    def hotkey(self, spec: str) -> None:
        self._repo.set("hotkey", spec)

    @property
    def default_time(self) -> time:
        """The time used when a reminder has a date but no time."""
        try:
            return time.fromisoformat(self._repo.get("default_time") or "")
        except ValueError:
            return DEFAULT_TIME

    @default_time.setter
    def default_time(self, value: time) -> None:
        self._repo.set("default_time", f"{value:%H:%M}")
