"""Registers the global hotkey via `RegisterHotKey`, delivered through `NativeEventRouter`.

Productionizes spike experiment 2. A conflict (another app owns the combination) is not fatal:
the app keeps running and reports the failure. See docs/ARCHITECTURE.md section 8.
"""

import ctypes
import logging
from ctypes import wintypes

from PySide6.QtCore import QObject, Signal

from remindme.platform_win.native_event_router import NativeEventRouter

logger = logging.getLogger(__name__)

WM_HOTKEY = 0x0312
MOD_ALT = 0x1
MOD_CONTROL = 0x2
MOD_SHIFT = 0x4
MOD_WIN = 0x8
MOD_NOREPEAT = 0x4000  # do not re-fire while the keys are held down

_MODIFIERS = {"alt": MOD_ALT, "ctrl": MOD_CONTROL, "shift": MOD_SHIFT, "win": MOD_WIN}

HOTKEY_ID = 1
ERROR_HOTKEY_ALREADY_REGISTERED = 1409

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
_user32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]


def parse_spec(spec: str) -> tuple[int, int]:
    """Parse a spec such as "ctrl+alt+r" into (modifier flags, virtual-key code)."""
    parts = [p.strip().lower() for p in spec.split("+") if p.strip()]
    if len(parts) < 2:
        raise ValueError(f"hotkey spec needs at least one modifier and a key: {spec!r}")
    *mod_names, key = parts
    modifiers = 0
    for name in mod_names:
        if name not in _MODIFIERS:
            raise ValueError(f"unknown modifier {name!r} in hotkey spec {spec!r}")
        modifiers |= _MODIFIERS[name]
    if len(key) == 1 and key.isalnum():
        vk = ord(key.upper())
    elif key.startswith("f") and key[1:].isdigit() and 1 <= int(key[1:]) <= 24:
        vk = 0x70 + int(key[1:]) - 1
    else:
        raise ValueError(f"unsupported key {key!r} in hotkey spec {spec!r}")
    return modifiers, vk


class HotkeyManager(QObject):
    """Owns at most one global hotkey at a time."""

    triggered = Signal()
    registration_failed = Signal(str)

    def __init__(self, hwnd: int, router: NativeEventRouter, parent: QObject | None = None):
        super().__init__(parent)
        self._hwnd = hwnd
        self._registered = False
        router.on(WM_HOTKEY, self._on_hotkey)

    def register(self, spec: str) -> bool:
        """Unregister any previous hotkey and register `spec`. Returns whether it succeeded."""
        self.unregister()
        modifiers, vk = parse_spec(spec)
        ok = _user32.RegisterHotKey(self._hwnd, HOTKEY_ID, modifiers | MOD_NOREPEAT, vk)
        if not ok:
            err = ctypes.get_last_error()
            logger.warning("could not register hotkey %r: error %s", spec, err)
            reason = (
                "is already used by another application"
                if err == ERROR_HOTKEY_ALREADY_REGISTERED
                else "could not be registered"
            )
            name = "+".join(part.capitalize() for part in spec.split("+"))
            self.registration_failed.emit(f"The hotkey {name} {reason}.")
            return False
        self._registered = True
        return True

    def unregister(self) -> None:
        if self._registered:
            _user32.UnregisterHotKey(self._hwnd, HOTKEY_ID)
            self._registered = False

    def _on_hotkey(self, msg: wintypes.MSG) -> None:
        if msg.wParam == HOTKEY_ID:
            self.triggered.emit()
