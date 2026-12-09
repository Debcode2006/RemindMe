import pytest
from PySide6.QtCore import QDateTime, Qt
from PySide6.QtTest import QTest

from conftest import NOW
from remindme.services.reminder_service import ReminderService
from remindme.storage.repository import ReminderRepository
from remindme.ui.new_reminder import NewReminderWindow


@pytest.fixture
def service(db, clock):
    return ReminderService(ReminderRepository(db), clock)


@pytest.fixture
def window(qapp, service):
    w = NewReminderWindow(service)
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
    def test_show_event_resets_the_form(self, window):
        window._title.setText("stale text")
        window.show()
        assert window._title.text() == ""

    def test_escape_hides_the_window(self, window):
        window.show()
        assert window.isVisible()
        QTest.keyClick(window, Qt.Key.Key_Escape)
        assert not window.isVisible()
