import pytest

from remindme.app import App, _command_for
from remindme.platform_win.single_instance import SingleInstance
from remindme.services.scheduler_core import Reason
from remindme.storage.database import open_database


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
    a = App(single_instance, open_database(tmp_path / "data"))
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
        app._on_command("not-a-command")  # must not raise

    def test_single_instance_show_view_command_opens_view_reminders(self, app):
        app._on_command("show-view")
        assert app.view_window.isVisible()

    def test_tray_view_reminders_action_opens_view_reminders(self, app):
        app.tray.view_reminders_action.trigger()
        assert app.view_window.isVisible()

    def test_new_reminder_view_button_opens_view_reminders(self, app):
        app.new_reminder_window.view_requested.emit()
        assert app.view_window.isVisible()

    def test_tray_settings_action_opens_settings(self, app):
        app.tray.settings_action.trigger()
        assert app.settings_dialog.isVisible()
        app.settings_dialog.reject()

    def test_a_refused_hotkey_keeps_the_previous_one(self, app, monkeypatch):
        tried = []
        monkeypatch.setattr(
            app.hotkey, "register", lambda spec: tried.append(spec) or spec != "ctrl+f9"
        )
        assert app.change_hotkey("ctrl+f9") is False
        assert (app.settings.hotkey, tried) == ("ctrl+alt+r", ["ctrl+f9", "ctrl+alt+r"])
        assert app.change_hotkey("ctrl+f8") is True
        assert app.settings.hotkey == "ctrl+f8"

    def test_view_reminders_is_built_only_when_first_needed(self, app):
        assert app._view_window is None


def add_overdue(app, title: str):
    """Insert a reminder that fell due a minute ago (create() would reject a past time)."""
    now = app.clock.now()
    with app.repo.transaction():
        return app.repo.add(title, now - 60, now - 120)


@pytest.fixture
def balloons(app, monkeypatch):
    shown: list[tuple[str, str]] = []
    monkeypatch.setattr(
        app.tray, "showMessage", lambda title, text, *_: shown.append((title, text))
    )
    monkeypatch.setattr(app.alerts, "_is_screen_locked", lambda: False)
    return shown


class TestAlertWiring:
    def test_due_reminders_reach_the_alert_window_and_are_recorded(self, app, balloons):
        r = add_overdue(app, "Call mum")
        app.scheduler.due.emit([r])
        assert app.alert_window.isVisible()
        assert app.alert_window.reminder_ids() == [r.id]
        assert app.reminder_service.get(r.id).alerted_for_due_at == r.due_at
        app.alert_window.hide()

    def test_one_due_reminder_shows_its_title_in_the_balloon(self, app, balloons):
        app.scheduler.due.emit([add_overdue(app, "Call mum")])
        assert balloons == [("Reminder", "Call mum")]
        app.alert_window.hide()

    def test_several_due_reminders_share_one_balloon(self, app, balloons):
        app.scheduler.due.emit([add_overdue(app, "Call mum"), add_overdue(app, "Pay rent")])
        assert balloons == [("Reminder", "2 reminders due")]
        app.alert_window.hide()

    def test_tray_tooltip_counts_overdue_reminders(self, app, balloons):
        app.scheduler.due.emit([add_overdue(app, "Call mum")])
        assert app.tray.toolTip() == "RemindMe — 1 overdue"
        app.alert_window.complete_all()
        assert app.tray.toolTip() == "RemindMe"

    def test_recording_an_alert_does_not_retrigger_the_scheduler(self, app, balloons):
        r = add_overdue(app, "Call mum")
        app.scheduler._pending_reason = None
        app.scheduler.due.emit([r])
        assert app.scheduler._pending_reason is None
        app.alert_window.hide()

    def test_acting_on_an_alert_does_retrigger_the_scheduler(self, app, balloons):
        r = add_overdue(app, "Call mum")
        app.scheduler.due.emit([r])
        app.scheduler._pending_reason = None
        app.alert_window.snooze(r.id, 600)
        assert app.scheduler._pending_reason == Reason.MUTATION

    def test_a_scheduler_failure_is_reported_once(self, app, balloons):
        app.scheduler.evaluation_failed.emit("tick")
        app.scheduler.evaluation_failed.emit("tick")
        assert len(balloons) == 1
        assert "Could not check" in balloons[0][1]
