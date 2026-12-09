import ctypes

import pytest

from remindme.platform_win.native_event_router import NativeEventRouter
from remindme.platform_win.system_event_source import (
    PBT_APMRESUMEAUTOMATIC,
    PBT_APMRESUMESUSPEND,
    PBT_POWERSETTINGCHANGE,
    POWERBROADCAST_SETTING,
    WM_POWERBROADCAST,
    WM_TIMECHANGE,
    WM_WTSSESSION_CHANGE,
    WTS_SESSION_LOCK,
    WTS_SESSION_UNLOCK,
    SystemEventSource,
)


class FakeMsg:
    def __init__(self, w_param=0, l_param=0):
        self.wParam = w_param
        self.lParam = l_param


@pytest.fixture
def hwnd(qapp):
    from PySide6.QtWidgets import QWidget

    widget = QWidget()
    yield int(widget.winId())
    widget.deleteLater()


@pytest.fixture
def source(hwnd):
    return SystemEventSource(hwnd, NativeEventRouter())


class TestPowerMessages:
    @pytest.mark.parametrize("code", [PBT_APMRESUMESUSPEND, PBT_APMRESUMEAUTOMATIC])
    def test_resume_codes_emit_resumed(self, source, code):
        seen = []
        source.resumed.connect(lambda: seen.append(True))
        source._on_power(FakeMsg(w_param=code))
        assert seen == [True]

    def test_unrelated_power_code_emits_nothing(self, source):
        seen = []
        source.resumed.connect(lambda: seen.append(True))
        source.display_on.connect(lambda: seen.append(True))
        source._on_power(FakeMsg(w_param=0xA))  # APMPOWERSTATUSCHANGE
        assert seen == []

    def test_display_on_setting_change_emits_display_on(self, source):
        setting = POWERBROADCAST_SETTING()
        setting.PowerSetting = source._display_guid
        setting.Data[0] = 1  # on
        seen = []
        source.display_on.connect(lambda: seen.append(True))
        source._on_power(FakeMsg(w_param=PBT_POWERSETTINGCHANGE, l_param=ctypes.addressof(setting)))
        assert seen == [True]

    def test_display_off_setting_change_emits_nothing(self, source):
        setting = POWERBROADCAST_SETTING()
        setting.PowerSetting = source._display_guid
        setting.Data[0] = 0  # off
        seen = []
        source.display_on.connect(lambda: seen.append(True))
        source._on_power(FakeMsg(w_param=PBT_POWERSETTINGCHANGE, l_param=ctypes.addressof(setting)))
        assert seen == []


class TestSessionMessages:
    def test_lock_emits_locked(self, source):
        seen = []
        source.locked.connect(lambda: seen.append(True))
        source._on_session(FakeMsg(w_param=WTS_SESSION_LOCK))
        assert seen == [True]

    def test_unlock_emits_unlocked(self, source):
        seen = []
        source.unlocked.connect(lambda: seen.append(True))
        source._on_session(FakeMsg(w_param=WTS_SESSION_UNLOCK))
        assert seen == [True]


class TestTimeChange:
    def test_emits_time_changed(self, source):
        seen = []
        source.time_changed.connect(lambda: seen.append(True))
        source._on_time_change(FakeMsg())
        assert seen == [True]


def test_registers_its_handlers_on_the_router(hwnd):
    router = NativeEventRouter()
    SystemEventSource(hwnd, router)
    assert WM_POWERBROADCAST in router._handlers
    assert WM_WTSSESSION_CHANGE in router._handlers
    assert WM_TIMECHANGE in router._handlers
