import pytest
from PySide6.QtCore import QDateTime, Qt
from PySide6.QtTest import QTest

from conftest import NOW
from remindme.services.reminder_service import ReminderService
from remindme.services.settings import SettingsService
from remindme.storage.repository import ReminderRepository, SettingsRepository
from remindme.ui.new_reminder import NewReminderWindow


@pytest.fixture
def service(db, clock):
    return ReminderService(ReminderRepository(db), clock)


@pytest.fixture
def window(qapp, service, db, clock):
    w = NewReminderWindow(service, clock, SettingsService(SettingsRepository(db)))
    yield w
    w.deleteLater()


class TestCreate:
    def test_create_button_creates_a_reminder_and_shows_confirmation(self, window, service):
        window._title.setText("Buy milk")
        window._when.setDateTime(QDateTime.fromSecsSinceEpoch(NOW + 3600))
        window._on_create()
        assert service.list_upcoming()[0].title == "Buy milk"
        assert "Buy milk" in window._status.text()

    def test_enter_in_the_title_field_creates_the_reminder(self, window, service):
        window._title.setText("Call the dentist")
        window._when.setDateTime(QDateTime.fromSecsSinceEpoch(NOW + 3600))
        QTest.keyClick(window._title, Qt.Key.Key_Return)
        assert service.list_upcoming()[0].title == "Call the dentist"

    def test_empty_title_shows_an_error_and_creates_nothing(self, window, service):
        window._when.setDateTime(QDateTime.fromSecsSinceEpoch(NOW + 3600))
        window._on_create()
        assert service.list_upcoming() == []
        assert window._status.text()  # some error is shown

    def test_a_past_time_shows_an_error_and_creates_nothing(self, window, service):
        window._title.setText("Too late")
        window._when.setDateTime(QDateTime.fromSecsSinceEpoch(NOW - 3600))
        window._on_create()
        assert service.list_upcoming() == []
        assert "already passed" in window._status.text()


class TestResetAndEscape:
    def test_opening_starts_afresh_but_reopening_keeps_what_is_being_written(self, window):
        window._title.setText("stale text")
        window.open()
        assert window._title.text() == ""
        window._title.setText("half written")
        window.open()  # e.g. the hotkey pressed again
        assert window._title.text() == "half written"

    def test_escape_hides_the_window(self, window):
        window.show()
        assert window.isVisible()
        QTest.keyClick(window, Qt.Key.Key_Escape)
        assert not window.isVisible()


class TestViewReminders:
    def test_view_reminders_button_asks_for_the_view_window(self, window):
        from PySide6.QtWidgets import QPushButton

        asked = []
        window.view_requested.connect(lambda: asked.append(True))
        button = next(b for b in window.findChildren(QPushButton) if b.text() == "View Reminders")
        button.click()
        assert asked == [True]

    def test_enter_still_creates_rather_than_opening_the_view(self, window, service):
        asked = []
        window.view_requested.connect(lambda: asked.append(True))
        window._title.setText("Call the dentist")
        window._when.setDateTime(QDateTime.fromSecsSinceEpoch(NOW + 3600))
        QTest.keyClick(window._title, Qt.Key.Key_Return)
        assert asked == []
        assert service.list_upcoming()[0].title == "Call the dentist"


class TestAfterCreating:
    @pytest.fixture
    def created(self, window):
        window.open()
        window._title.setText("Buy milk")
        window._on_create()
        return window

    def test_a_second_enter_does_not_create_a_duplicate(self, created, service):
        QTest.keyClick(created._title, Qt.Key.Key_Return)
        assert len(service.list_upcoming()) == 1

    def test_typing_again_starts_another_reminder_and_keeps_the_window(self, created):
        created._title.selectAll()
        QTest.keyClicks(created._title, "Pay")
        assert created._title.text() == "Pay"
        assert not created._hide_timer.isActive()


class TestSentence:
    def test_enter_fills_in_the_fields_and_enter_again_creates(self, window, service):
        window.open()
        QTest.keyClicks(window._sentence, "call mum in 2 hours")
        QTest.keyClick(window._sentence, Qt.Key.Key_Return)
        assert window._title.text() == "Call mum"
        assert service.list_upcoming() == []  # shown for confirmation first
        QTest.keyClick(window._create, Qt.Key.Key_Return)
        (reminder,) = service.list_upcoming()
        assert reminder.title == "Call mum"
        assert 0 <= reminder.due_at - (NOW + 7200) < 60

    def test_create_interprets_an_unread_sentence_before_saving(self, window, service):
        window._sentence.setText("call mum in 2 hours")
        window._on_create()
        assert service.list_upcoming() == []
        assert window._title.text() == "Call mum"

    def test_a_sentence_without_a_time_asks_for_one(self, window):
        window._sentence.setText("buy milk")
        window.interpret()
        assert window._title.text() == "Buy milk"
        assert "No date or time found" in window._status.text()


def test_reminders_are_due_on_the_minute(window, service):
    window._title.setText("On time")
    window._on_create()
    assert service.list_upcoming()[0].due_at % 60 == 0
