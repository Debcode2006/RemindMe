import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from remindme.domain.models import Status
from remindme.services.reminder_service import ReminderService
from remindme.storage.repository import ReminderRepository
from remindme.ui import view_reminders
from remindme.ui.view_reminders import COMPLETED, OVERDUE, UPCOMING, ViewRemindersWindow


@pytest.fixture
def service(db, clock):
    return ReminderService(ReminderRepository(db), clock)


@pytest.fixture
def answers():
    """What the fake dialogs return; None means the user cancelled."""
    return {"pick": None, "edit": None}


@pytest.fixture
def window(qapp, service, clock, answers):
    w = ViewRemindersWindow(
        service,
        clock,
        pick=lambda *_: answers["pick"],
        ask_edit=lambda *_: answers["edit"],
    )
    yield w
    w.hide()
    w.deleteLater()


def rows(window, tab) -> list[tuple[str, str]]:
    tree = window.trees[tab]
    return [
        (tree.topLevelItem(i).text(0), tree.topLevelItem(i).text(1))
        for i in range(tree.topLevelItemCount())
    ]


def titles(window, tab) -> list[str]:
    return [title for title, _ in rows(window, tab)]


@pytest.fixture
def sample(service, clock):
    """One overdue, two upcoming, one completed."""
    late = service.create("Pay rent", clock.now() + 60)
    clock.advance(10 * 60)
    soon = service.create("Call mum", clock.now() + 3600)
    later = service.create("Water plants", clock.now() + 7200)
    done = service.create("Buy milk", clock.now() + 600)
    service.complete(done.id)
    return {"late": late, "soon": soon, "later": later, "done": done}


class TestSections:
    def test_each_reminder_appears_in_its_section(self, window, sample):
        window.refresh()
        assert titles(window, OVERDUE) == ["Pay rent"]
        assert titles(window, UPCOMING) == ["Call mum", "Water plants"]
        assert titles(window, COMPLETED) == ["Buy milk"]

    def test_tab_labels_show_counts(self, window, sample):
        window.refresh()
        assert window.tabs.tabText(OVERDUE) == "Overdue (1)"
        assert window.tabs.tabText(UPCOMING) == "Upcoming (2)"

    def test_overdue_rows_say_how_late_they_are(self, window, sample):
        window.refresh()
        assert "9 min overdue" in rows(window, OVERDUE)[0][1]

    def test_lists_follow_changes_made_elsewhere(self, window, service, clock, sample):
        clock.advance(60)
        service.complete(sample["soon"].id)  # e.g. from the alert window; newest done first
        assert titles(window, UPCOMING) == ["Water plants"]
        assert titles(window, COMPLETED) == ["Call mum", "Buy milk"]

    def test_refresh_moves_reminders_to_overdue_as_time_passes(self, window, clock, sample):
        clock.advance(3601)
        window.refresh()
        assert titles(window, OVERDUE) == ["Pay rent", "Call mum"]

    def test_completed_tab_offers_show_more_only_when_the_page_is_full(
        self, window, service, clock, monkeypatch
    ):
        monkeypatch.setattr(view_reminders, "COMPLETED_PAGE", 2)
        window._completed_limit = 2
        for title in ("a", "b", "c"):
            service.complete(service.create(title, clock.now() + 60).id)
        window.tabs.setCurrentIndex(COMPLETED)
        assert len(titles(window, COMPLETED)) == 2
        assert window.show_more_button.isVisibleTo(window)
        window.show_more_button.click()
        assert len(titles(window, COMPLETED)) == 3
        assert not window.show_more_button.isVisibleTo(window)


class TestButtons:
    def test_actions_are_disabled_until_a_row_is_selected(self, window, sample):
        window.tabs.setCurrentIndex(UPCOMING)
        assert not window.done_button.isEnabled()
        window.select(UPCOMING, sample["soon"].id)
        assert window.done_button.isEnabled()

    def test_completed_tab_offers_only_reopen_and_delete(self, window, sample):
        window.select(COMPLETED, sample["done"].id)
        visible = [b.text() for b in window._buttons() if b.isVisibleTo(window)]
        assert visible == ["Reopen…", "Delete"]


class TestActions:
    def test_done(self, window, service, sample):
        window.select(UPCOMING, sample["soon"].id)
        window.done_button.click()
        assert service.get(sample["soon"].id).status is Status.COMPLETED

    def test_snooze_from_the_reschedule_menu(self, window, service, clock, sample):
        window.select(OVERDUE, sample["late"].id)
        next(a for a in window.reschedule_menu.actions() if a.text() == "Snooze 1 hour").trigger()
        assert service.get(sample["late"].id).due_at == clock.now() + 3600

    def test_edit_changes_title_and_time(self, window, service, clock, answers, sample):
        new_due = clock.now() + 3 * 3600
        new_due -= new_due % 60
        answers["edit"] = ("Call mum about Sunday", new_due)
        window.select(UPCOMING, sample["soon"].id)
        window.edit_button.click()
        edited = service.get(sample["soon"].id)
        assert (edited.title, edited.due_at) == ("Call mum about Sunday", new_due)

    def test_editing_only_the_title_of_an_overdue_reminder_keeps_its_time(
        self, window, service, answers, sample
    ):
        late = sample["late"]
        answers["edit"] = ("Pay rent today", late.due_at - late.due_at % 60)
        window.select(OVERDUE, late.id)
        window.edit_button.click()
        edited = service.get(late.id)
        assert (edited.title, edited.due_at) == ("Pay rent today", late.due_at)
        assert window.message.text() == ""

    def test_ok_without_changes_is_a_quiet_no_op(self, window, service, answers, sample):
        soon = sample["soon"]
        answers["edit"] = (soon.title, soon.due_at - soon.due_at % 60)
        window.select(UPCOMING, soon.id)
        window.edit_button.click()
        assert window.message.text() == ""

    def test_cancelled_edit_changes_nothing(self, window, service, sample):
        window.select(UPCOMING, sample["soon"].id)
        window.edit_button.click()
        assert service.get(sample["soon"].id) == sample["soon"]

    def test_edit_to_a_past_time_shows_the_rule_message(
        self, window, service, clock, answers, sample
    ):
        answers["edit"] = ("Call mum", clock.now() - 3600)
        window.select(UPCOMING, sample["soon"].id)
        window.edit_button.click()
        assert "already passed" in window.message.text()

    def test_reopen_asks_for_a_new_time(self, window, service, clock, answers, sample):
        answers["pick"] = clock.now() + 7200
        window.select(COMPLETED, sample["done"].id)
        window.reopen_button.click()
        reopened = service.get(sample["done"].id)
        assert (reopened.status, reopened.due_at) == (Status.PENDING, clock.now() + 7200)

    def test_double_clicking_a_completed_row_reopens_rather_than_edits(
        self, window, service, clock, answers, sample
    ):
        answers["pick"] = clock.now() + 7200
        answers["edit"] = ("should not be used", clock.now() + 60)
        window.select(COMPLETED, sample["done"].id)
        window._on_double_click()
        assert service.get(sample["done"].id).title == "Buy milk"
        assert service.get(sample["done"].id).status is Status.PENDING


class TestDeleteAndUndo:
    def test_delete_offers_undo(self, window, service, sample):
        window.select(UPCOMING, sample["soon"].id)
        window.delete_button.click()
        assert service.get(sample["soon"].id).status is Status.DELETED
        assert titles(window, UPCOMING) == ["Water plants"]
        assert window.undo_button.isVisibleTo(window)
        assert "Call mum" in window.undo_label.text()

    def test_undo_restores_the_reminder(self, window, service, sample):
        window.select(UPCOMING, sample["soon"].id)
        window.delete_button.click()
        window.undo_button.click()
        assert service.get(sample["soon"].id).status is Status.PENDING
        assert not window.undo_button.isVisibleTo(window)

    def test_undo_expires(self, window, sample):
        window.select(UPCOMING, sample["soon"].id)
        window.delete_button.click()
        window._undo_timer.timeout.emit()
        assert not window.undo_button.isVisibleTo(window)
        assert window._undo_id is None

    def test_undo_restores_a_completed_reminder_as_completed(self, window, service, sample):
        window.select(COMPLETED, sample["done"].id)
        window.delete_button.click()
        window.undo_button.click()
        assert service.get(sample["done"].id).status is Status.COMPLETED

    def test_delete_key_deletes_the_selection(self, window, service, sample):
        window.select(UPCOMING, sample["later"].id)
        QTest.keyClick(window, Qt.Key.Key_Delete)
        assert service.get(sample["later"].id).status is Status.DELETED


class TestShowing:
    def test_open_shows_and_escape_hides(self, window):
        window.open()
        assert window.isVisible()
        QTest.keyClick(window, Qt.Key.Key_Escape)
        assert not window.isVisible()
