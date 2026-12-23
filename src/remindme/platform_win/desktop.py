"""Whether the user's own desktop is the one on screen (not the lock screen or a UAC prompt).

An alert shown while the secure desktop is active would sit behind the lock screen, so the
`AlertCoordinator` defers until this returns True. See docs/ARCHITECTURE.md section 7.
"""

import ctypes
from ctypes import wintypes

DESKTOP_SWITCHDESKTOP = 0x0100

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_user32.OpenInputDesktop.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
_user32.OpenInputDesktop.restype = wintypes.HANDLE
_user32.SwitchDesktop.argtypes = [wintypes.HANDLE]
_user32.SwitchDesktop.restype = wintypes.BOOL
_user32.CloseDesktop.argtypes = [wintypes.HANDLE]
_user32.CloseDesktop.restype = wintypes.BOOL


def set_app_id(app_id: str) -> None:
    """Group taskbar buttons and notifications under the installer's Start Menu shortcut."""
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(ctypes.c_wchar_p(app_id))


def is_input_desktop_available() -> bool:
    """True when the interactive desktop can receive our windows (the screen is not locked).

    While the screen is locked the input desktop is the secure Winlogon desktop: opening it is
    denied, or switching to it fails. Either way, an alert would not be seen.
    """
    handle = _user32.OpenInputDesktop(0, False, DESKTOP_SWITCHDESKTOP)
    if not handle:
        return False
    try:
        return bool(_user32.SwitchDesktop(handle))
    finally:
        _user32.CloseDesktop(handle)


def is_screen_locked() -> bool:
    return not is_input_desktop_available()
