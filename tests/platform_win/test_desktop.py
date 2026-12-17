from remindme.platform_win import desktop


class FakeUser32:
    def __init__(self, handle: int, switch_ok: bool):
        self.handle = handle
        self.switch_ok = switch_ok
        self.closed: list[int] = []

    def OpenInputDesktop(self, flags, inherit, access):  # noqa: N802 - Win32 name
        assert access == desktop.DESKTOP_SWITCHDESKTOP
        return self.handle

    def SwitchDesktop(self, handle):  # noqa: N802
        return self.switch_ok

    def CloseDesktop(self, handle):  # noqa: N802
        self.closed.append(handle)
        return True


def test_unlocked_session_is_available(monkeypatch):
    fake = FakeUser32(handle=42, switch_ok=True)
    monkeypatch.setattr(desktop, "_user32", fake)
    assert desktop.is_input_desktop_available() is True
    assert desktop.is_screen_locked() is False
    assert fake.closed == [42, 42]


def test_access_denied_to_the_input_desktop_means_locked(monkeypatch):
    fake = FakeUser32(handle=0, switch_ok=False)
    monkeypatch.setattr(desktop, "_user32", fake)
    assert desktop.is_screen_locked() is True
    assert fake.closed == []  # nothing was opened, so nothing to close


def test_a_desktop_that_cannot_be_switched_to_means_locked(monkeypatch):
    fake = FakeUser32(handle=7, switch_ok=False)
    monkeypatch.setattr(desktop, "_user32", fake)
    assert desktop.is_screen_locked() is True
    assert fake.closed == [7]  # the handle is still closed


def test_the_real_call_returns_a_bool():
    """Smoke test against the real API; the test runner itself is on an unlocked desktop."""
    assert isinstance(desktop.is_input_desktop_available(), bool)
