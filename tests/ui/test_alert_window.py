import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from remindme.domain.models import Status
from remindme.services.reminder_service import ReminderService
from remindme.storage.repository import ReminderRepository
from remindme.ui.alert_window import AlertWindow


@pytest.fixture
def service(db, clock):
    return ReminderService(ReminderRepository(db), clock)


@pytest.fixture
def picked():
    """What the fake "Pick date and time…" dialog returns; None means cancelled."""
    return {"value": None}


@pytest.fixture
def window(qapp, service, clock, picked):
    w = AlertWindow(service, clock, pick=lambda *_: picked["value"])
    yield w
    w.hide()
    w.deleteLater()


def make_due(service, clock, *titles):
    reminders = [service.create(title, clock.now() + 60) for title in titles]
    clock.advance(5 * 60 + 60)  # five minutes overdue
    return [service.get(r.id) for r in reminders]


def trigger(menu, text):
    next(a for a in menu.actions() if a.text() == text).trigger()


class TestPresent:
    def test_shows_each_reminder_with_its_time_and_how_overdue(self, window, service, clock):
        (a,) = make_due(service, clock, "Call mum")
        window.present([a])
        row = window._rows[a.id]
        assert window.isVisible()
        assert row.title_label.text() == "Call mum"
        assert "5 min overdue" in row.detail_label.text()
        assert window._heading.text() == "1 reminder due"

    def test_several_due_together_share_one_window_with_bulk_actions(self, window, service, clock):
        reminders = make_due(service, clock, "Call mum", "Pay rent")
        window.present(reminders)
        assert window.reminder_ids() == [r.id for r in reminders]
        assert window._heading.text() == "2 reminders due"
        assert window.done_all_button.isVisibleTo(window)
        assert window.reschedule_all_button.isVisibleTo(window)

    def test_a_single_reminder_hides_the_bulk_actions(self, window, service, clock):
        window.present(make_due(service, clock, "Call mum"))
        assert not window.done_all_button.isVisibleTo(window)

    def test_new_reminders_merge_into_the_open_window(self, window, service, clock):
        (a,) = make_due(service, clock, "Call mum")
        window.present([a])
        (b,) = make_due(service, clock, "Pay rent")
        window.present([a, b])  # a resurfaces with b: no duplicate row
        assert window.reminder_ids() == [a.id, b.id]

    def test_shows_without_taking_focus_and_stays_on_top(self, window):
        assert window.testAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        assert window.windowFlags() & Qt.WindowType.WindowStaysOnTopHint

    def test_titles_are_plain_text_not_html(self, window, service, clock):
        (a,) = make_due(service, clock, "<b>not bold</b>")
        window.present([a])
        assert window._rows[a.id].title_label.textFormat() == Qt.TextFormat.PlainText


class TestActions:
    def test_done_completes_and_removes_the_row(self, window, service, clock):
        a, b = make_due(service, clock, "Call mum", "Pay rent")
        window.present([a, b])
        window._rows[a.id].done_button.click()
        assert service.get(a.id).status is Status.COMPLETED
        assert window.reminder_ids() == [b.id]
        assert window._heading.text() == "1 reminder due"

    def test_completing_the_last_row_hides_the_window(self, window, service, clock):
        (a,) = make_due(service, clock, "Call mum")
        window.present([a])
        window._rows[a.id].done_button.click()
        assert not window.isVisible()

    def test_snooze_preset_reschedules_from_now(self, window, service, clock):
        (a,) = make_due(service, clock, "Call mum")
        window.present([a])
        trigger(window._rows[a.id].reschedule_menu, "Snooze 10 minutes")
        assert service.get(a.id).due_at == clock.now() + 600
        assert window.reminder_ids() == []

    def test_pick_date_and_time_reschedules_to_the_chosen_time(
        self, window, service, clock, picked
    ):
        (a,) = make_due(service, clock, "Call mum")
        window.present([a])
        picked["value"] = clock.now() + 2 * 24 * 3600
        trigger(window._rows[a.id].reschedule_menu, "Pick date and time…")
        assert service.get(a.id).due_at == picked["value"]

    def test_picking_a_past_time_shows_the_rule_message_and_keeps_the_row(
        self, window, service, clock, picked
    ):
        (a,) = make_due(service, clock, "Call mum")
        window.present([a])
        picked["value"] = clock.now() - 60
        trigger(window._rows[a.id].reschedule_menu, "Pick date and time…")
        assert "already passed" in window._message.text()
        assert window.reminder_ids() == [a.id]

    def test_done_all_completes_every_row(self, window, service, clock):
        reminders = make_due(service, clock, "Call mum", "Pay rent", "Water plants")
        window.present(reminders)
        window.done_all_button.click()
        assert all(service.get(r.id).status is Status.COMPLETED for r in reminders)
        assert not window.isVisible()

    def test_reschedule_all_snoozes_every_row(self, window, service, clock):
        reminders = make_due(service, clock, "Call mum", "Pay rent")
        window.present(reminders)
        trigger(window.reschedule_all_menu, "Snooze 1 hour")
        assert {service.get(r.id).due_at for r in reminders} == {clock.now() + 3600}

    def test_no_button_is_a_default_so_enter_does_nothing(self, window, service, clock):
        (a,) = make_due(service, clock, "Call mum")
        window.present([a])
        QTest.keyClick(window, Qt.Key.Key_Return)
        assert service.get(a.id).status is Status.PENDING


class TestClosingAndOutsideChanges:
    def test_escape_hides_and_leaves_the_reminder_pending(self, window, service, clock):
        (a,) = make_due(service, clock, "Call mum")
        window.present([a])
        QTest.keyClick(window, Qt.Key.Key_Escape)
        assert not window.isVisible()
        assert service.get(a.id).status is Status.PENDING

    def test_a_reminder_completed_elsewhere_disappears_from_the_window(
        self, window, service, clock
    ):
        a, b = make_due(service, clock, "Call mum", "Pay rent")
        window.present([a, b])
        service.complete(a.id)  # e.g. from View Reminders
        assert window.reminder_ids() == [b.id]

    def test_a_title_edited_elsewhere_updates_the_row(self, window, service, clock):
        (a,) = make_due(service, clock, "Call mum")
        window.present([a])
        service.update(a.id, title="Call mum back")
        assert window._rows[a.id].title_label.text() == "Call mum back"

    def test_refresh_keeps_the_overdue_text_current(self, window, service, clock):
        (a,) = make_due(service, clock, "Call mum")
        window.present([a])
        clock.advance(3600)
        window.refresh()
        assert "1 h 5 min overdue" in window._rows[a.id].detail_label.text()
