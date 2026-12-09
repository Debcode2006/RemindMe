"""Translates Win32 power, session and clock messages into Qt signals.

Promotes spike experiment 3's findings: suspend/resume, lock/unlock, display-on and
`WM_TIMECHANGE` all arrive reliably on Modern Standby. See docs/ARCHITECTURE.md section 8.
"""

import ctypes
import logging
import uuid
from ctypes import wintypes

from PySide6.QtCore import QObject, Signal

from remindme.platform_win.native_event_router import NativeEventRouter

logger = logging.getLogger(__name__)

WM_TIMECHANGE = 0x001E
WM_POWERBROADCAST = 0x0218
WM_WTSSESSION_CHANGE = 0x02B1

PBT_APMRESUMESUSPEND = 0x7
PBT_APMRESUMEAUTOMATIC = 0x12
PBT_POWERSETTINGCHANGE = 0x8013

WTS_SESSION_LOCK = 0x7
WTS_SESSION_UNLOCK = 0x8

CONSOLE_DISPLAY_STATE_GUID = "6fe69556-704a-47a0-8f24-c28d936fda47"


class GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wintypes.DWORD),
        ("Data2", wintypes.WORD),
        ("Data3", wintypes.WORD),
        ("Data4", ctypes.c_ubyte * 8),
    ]

    @classmethod
    def parse(cls, value: str) -> "GUID":
        parsed = uuid.UUID(value)
        guid = cls()
        guid.Data1, guid.Data2, guid.Data3 = (
            parsed.time_low,
            parsed.time_mid,
            parsed.time_hi_version,
        )
        for i, byte in enumerate(parsed.bytes[8:]):
            guid.Data4[i] = byte
        return guid


class POWERBROADCAST_SETTING(ctypes.Structure):
    _fields_ = [
        ("PowerSetting", GUID),
        ("DataLength", wintypes.DWORD),
        ("Data", ctypes.c_ubyte * 4),
    ]


_user32 = ctypes.WinDLL("user32", use_last_error=True)
_wtsapi32 = ctypes.WinDLL("wtsapi32", use_last_error=True)
_user32.RegisterPowerSettingNotification.argtypes = [
    wintypes.HANDLE,
    ctypes.POINTER(GUID),
    wintypes.DWORD,
]
_user32.RegisterPowerSettingNotification.restype = wintypes.HANDLE
_user32.RegisterSuspendResumeNotification.argtypes = [wintypes.HANDLE, wintypes.DWORD]
_user32.RegisterSuspendResumeNotification.restype = wintypes.HANDLE
_wtsapi32.WTSRegisterSessionNotification.argtypes = [wintypes.HWND, wintypes.DWORD]


class SystemEventSource(QObject):
    """Emits a Qt signal for each system event the scheduler and alert window react to."""

    resumed = Signal()
    locked = Signal()
    unlocked = Signal()
    time_changed = Signal()
    display_on = Signal()

    def __init__(self, hwnd: int, router: NativeEventRouter, parent: QObject | None = None):
        super().__init__(parent)
        self._display_guid = GUID.parse(CONSOLE_DISPLAY_STATE_GUID)
        self._register(hwnd)
        router.on(WM_POWERBROADCAST, self._on_power)
        router.on(WM_WTSSESSION_CHANGE, self._on_session)
        router.on(WM_TIMECHANGE, self._on_time_change)

    def _register(self, hwnd: int) -> None:
        if not _user32.RegisterSuspendResumeNotification(hwnd, 0):
            logger.warning("RegisterSuspendResumeNotification failed: %s", ctypes.get_last_error())
        if not _wtsapi32.WTSRegisterSessionNotification(hwnd, 0):
            logger.warning("WTSRegisterSessionNotification failed: %s", ctypes.get_last_error())
        if not _user32.RegisterPowerSettingNotification(hwnd, ctypes.byref(self._display_guid), 0):
            logger.warning("RegisterPowerSettingNotification failed: %s", ctypes.get_last_error())

    def _on_power(self, msg: wintypes.MSG) -> None:
        if msg.wParam in (PBT_APMRESUMESUSPEND, PBT_APMRESUMEAUTOMATIC):
            self.resumed.emit()
        elif msg.wParam == PBT_POWERSETTINGCHANGE and msg.lParam:
            setting = ctypes.cast(msg.lParam, ctypes.POINTER(POWERBROADCAST_SETTING)).contents
            if bytes(setting.PowerSetting) == bytes(self._display_guid) and setting.Data[0]:
                self.display_on.emit()

    def _on_session(self, msg: wintypes.MSG) -> None:
        if msg.wParam == WTS_SESSION_LOCK:
            self.locked.emit()
        elif msg.wParam == WTS_SESSION_UNLOCK:
            self.unlocked.emit()

    def _on_time_change(self, msg: wintypes.MSG) -> None:
        self.time_changed.emit()
