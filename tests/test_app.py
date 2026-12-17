import pytest

from remindme.app import App, _command_for
from remindme.platform_win.single_instance import SingleInstance
from remindme.services.scheduler_core import Reason


class TestCommandFor:
    @pytest.mark.parametrize(
        ("args", "expected"),
        [
            (["--new"], "show-new"),
            (["--view"], "show-view"),
            (["--quit"], "quit"),
            (["--background"], None),
            ([], None),
            (["--background", "--new"], "show-new"),
        ],
    )
    def test_maps_the_known_launch_arguments(self, args, expected):
        assert _command_for(args) == expected


@pytest.fixture
def single_instance(qapp, tmp_path):
    instance = SingleInstance(tmp_path / "remindme.lock")
    assert instance.try_become_primary() is True
    yield instance
    instance._server.close()


@pytest.fixture
def app(qapp, tmp_path, single_instance):
    a = App(single_instance, data_dir=tmp_path / "data")
    yield a
    a.hotkey.unregister()
    a.db.close()


class TestLifetime:
    def test_closing_the_last_window_does_not_quit_the_tray_app(self, qapp, app):
        """Regression: Qt's default quit-on-last-window-closed made the X button exit RemindMe."""
        assert qapp.quitOnLastWindowClosed() is False


class TestWiring:
    def test_hotkey_trigger_shows_the_new_reminder_window(self, app):
        app.hotkey.triggered.emit()
        assert app.new_reminder_window.isVisible()

    def test_tray_new_reminder_action_shows_the_window(self, app):
        app.tray.new_reminder_action.trigger()
        assert app.new_reminder_window.isVisible()

    def test_creating_a_reminder_notifies_the_scheduler(self, app):
        app.reminder_service.create("Buy milk", app.clock.now() + 3600)
        assert app.scheduler._pending_reason == Reason.MUTATION

    def test_resume_event_notifies_the_scheduler(self, app):
        app.system_events.resumed.emit()
        assert app.scheduler._pending_reason == Reason.RESUME

    def test_single_instance_show_new_command_shows_the_window(self, app):
        app._on_command("show-new")
        assert app.new_reminder_window.isVisible()

    def test_single_instance_quit_command_does_not_raise(self, app):
        app._on_command("quit")  # posts a quit event; harmless without a running exec() loop

    def test_an_unknown_command_is_ignored(self, app):
        app._on_command("show-view")  # no View Reminders window yet (M4); must not raise
