"""Translates Win32 power, session and clock messages into Qt signals.

Promotes spike experiment 3's findings: suspend/resume, unlock and `WM_TIMECHANGE`
all arrive reliably on Modern Standby. See docs/ARCHITECTURE.md section 8.
"""

import ctypes
import logging
from ctypes import wintypes

from PySide6.QtCore import QObject, Signal

from remindme.platform_win.native_event_router import NativeEventRouter

logger = logging.getLogger(__name__)

WM_TIMECHANGE = 0x001E
WM_POWERBROADCAST = 0x0218
WM_WTSSESSION_CHANGE = 0x02B1

PBT_APMRESUMESUSPEND = 0x7
PBT_APMRESUMEAUTOMATIC = 0x12

WTS_SESSION_UNLOCK = 0x8

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_wtsapi32 = ctypes.WinDLL("wtsapi32", use_last_error=True)
_user32.RegisterSuspendResumeNotification.argtypes = [wintypes.HANDLE, wintypes.DWORD]
_user32.RegisterSuspendResumeNotification.restype = wintypes.HANDLE
_wtsapi32.WTSRegisterSessionNotification.argtypes = [wintypes.HWND, wintypes.DWORD]


class SystemEventSource(QObject):
    """Emits a Qt signal for each system event the scheduler reacts to."""

    resumed = Signal()
    unlocked = Signal()
    time_changed = Signal()

    def __init__(self, hwnd: int, router: NativeEventRouter, parent: QObject | None = None):
        super().__init__(parent)
        self._register(hwnd)
        router.on(WM_POWERBROADCAST, self._on_power)
        router.on(WM_WTSSESSION_CHANGE, self._on_session)
        router.on(WM_TIMECHANGE, self._on_time_change)

    def _register(self, hwnd: int) -> None:
        if not _user32.RegisterSuspendResumeNotification(hwnd, 0):
            logger.warning("RegisterSuspendResumeNotification failed: %s", ctypes.get_last_error())
        if not _wtsapi32.WTSRegisterSessionNotification(hwnd, 0):
            logger.warning("WTSRegisterSessionNotification failed: %s", ctypes.get_last_error())

    def _on_power(self, msg: wintypes.MSG) -> None:
        if msg.wParam in (PBT_APMRESUMESUSPEND, PBT_APMRESUMEAUTOMATIC):
            self.resumed.emit()

    def _on_session(self, msg: wintypes.MSG) -> None:
        if msg.wParam == WTS_SESSION_UNLOCK:
            self.unlocked.emit()

    def _on_time_change(self, msg: wintypes.MSG) -> None:
        self.time_changed.emit()
