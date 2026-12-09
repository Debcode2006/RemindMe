import os

import pytest

from remindme.platform_win.hotkey import (
    HOTKEY_ID,
    MOD_ALT,
    MOD_CONTROL,
    MOD_SHIFT,
    MOD_WIN,
    HotkeyManager,
    parse_spec,
)
from remindme.platform_win.native_event_router import NativeEventRouter


class TestParseSpec:
    def test_default_hotkey(self):
        assert parse_spec("ctrl+alt+r") == (MOD_CONTROL | MOD_ALT, ord("R"))

    def test_all_modifiers(self):
        modifiers, vk = parse_spec("ctrl+alt+shift+win+a")
        assert modifiers == MOD_CONTROL | MOD_ALT | MOD_SHIFT | MOD_WIN
        assert vk == ord("A")

    def test_function_key(self):
        assert parse_spec("ctrl+f5") == (MOD_CONTROL, 0x70 + 4)

    def test_is_case_insensitive_and_trims_whitespace(self):
        assert parse_spec(" Ctrl + Alt + R ") == (MOD_CONTROL | MOD_ALT, ord("R"))

    def test_rejects_a_bare_key_with_no_modifier(self):
        with pytest.raises(ValueError, match="modifier"):
            parse_spec("r")

    def test_rejects_an_unknown_modifier(self):
        with pytest.raises(ValueError, match="unknown modifier"):
            parse_spec("super+r")

    def test_rejects_an_unsupported_key(self):
        with pytest.raises(ValueError, match="unsupported key"):
            parse_spec("ctrl+alt+f99")

    def test_rejects_a_multi_character_non_function_key(self):
        with pytest.raises(ValueError, match="unsupported key"):
            parse_spec("ctrl+alt+enter")


@pytest.fixture
def hwnd(qapp):
    from PySide6.QtWidgets import QWidget

    widget = QWidget()
    yield int(widget.winId())
    widget.deleteLater()


@pytest.fixture
def manager(hwnd):
    m = HotkeyManager(hwnd, NativeEventRouter())
    yield m
    m.unregister()


class FakeMsg:
    def __init__(self, w_param):
        self.wParam = w_param


class TestDispatch:
    def test_matching_id_emits_triggered(self, manager):
        seen = []
        manager.triggered.connect(lambda: seen.append(True))
        manager._on_hotkey(FakeMsg(HOTKEY_ID))
        assert seen == [True]

    def test_other_id_is_ignored(self, manager):
        seen = []
        manager.triggered.connect(lambda: seen.append(True))
        manager._on_hotkey(FakeMsg(HOTKEY_ID + 1))
        assert seen == []


@pytest.mark.skipif(
    os.environ.get("QT_QPA_PLATFORM") == "offscreen",
    reason="RegisterHotKey needs a genuine Win32 window; the offscreen QPA platform fakes HWNDs "
    "(ARCHITECTURE.md section 15: real hotkey registration is covered by the manual checklist)",
)
class TestRegistration:
    def test_register_succeeds_and_unregister_is_idempotent(self, manager):
        assert manager.register("ctrl+alt+shift+f7") is True
        manager.unregister()
        manager.unregister()  # no-op the second time

    def test_a_conflicting_hotkey_reports_failure_without_raising(self, hwnd):
        first = HotkeyManager(hwnd, NativeEventRouter())
        second = HotkeyManager(hwnd, NativeEventRouter())
        try:
            assert first.register("ctrl+alt+shift+f8") is True
            failures = []
            second.registration_failed.connect(failures.append)
            assert second.register("ctrl+alt+shift+f8") is False
            assert len(failures) == 1
        finally:
            first.unregister()
            second.unregister()
