import time

import pytest
from PySide6.QtCore import QCoreApplication

from remindme.platform_win.single_instance import SingleInstance, send_command


def _pump_until(predicate, timeout_s=3.0):
    deadline = time.monotonic() + timeout_s
    while not predicate() and time.monotonic() < deadline:
        QCoreApplication.processEvents()
    return predicate()


@pytest.fixture
def primary(qapp, tmp_path):
    instance = SingleInstance(tmp_path / "remindme.lock")
    assert instance.try_become_primary() is True
    yield instance
    instance._server.close()


class TestElection:
    def test_first_instance_becomes_primary(self, primary):
        pass  # the fixture's own assertion is the test

    def test_creates_the_lock_files_parent_directory_if_missing(self, qapp, tmp_path):
        """A fresh %LOCALAPPDATA%\\RemindMe has no data directory yet on a clean machine."""
        missing_dir = tmp_path / "not-created-yet"
        instance = SingleInstance(missing_dir / "remindme.lock")
        assert instance.try_become_primary() is True
        instance._server.close()

    def test_second_instance_does_not(self, qapp, tmp_path, primary):
        second = SingleInstance(tmp_path / "remindme.lock")
        assert second.try_become_primary() is False

    def test_a_fresh_lock_path_lets_a_new_instance_become_primary(self, qapp, tmp_path):
        instance = SingleInstance(tmp_path / "other.lock")
        assert instance.try_become_primary() is True
        instance._server.close()


class TestCommandRelay:
    def test_send_command_reaches_the_primary(self, qapp, primary):
        received = []
        primary.command_received.connect(received.append)
        assert send_command("show-new") is True
        assert _pump_until(lambda: received)
        assert received == ["show-new"]

    def test_unknown_command_is_rejected_before_sending(self, qapp, primary):
        with pytest.raises(ValueError, match="unknown command"):
            send_command("delete-everything")

    def test_send_command_with_no_primary_running_returns_false(self, qapp, monkeypatch):
        monkeypatch.setattr(
            "remindme.platform_win.single_instance.SERVER_NAME", "RemindMe-no-such-instance"
        )
        assert send_command("show-new", timeout_ms=200) is False
