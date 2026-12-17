import gc

import pytest

from remindme.domain.models import Reminder, Status

NOW = 1_800_000_000  # a fixed "now" (UTC epoch seconds) for deterministic tests


def _destroy_pending_qt_objects() -> None:
    """Run the `deleteLater()` calls that tests queued.

    Tests have no running event loop, so deferred deletes never happen on their own. Left alone,
    every widget lives until interpreter shutdown, where Python may destroy the QApplication
    first: Qt then crashes with an access violation after all tests have passed.
    """
    from PySide6.QtCore import QCoreApplication, QEvent

    if QCoreApplication.instance() is None:
        return
    gc.collect()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


@pytest.fixture(autouse=True)
def _flush_qt_deletes():
    yield
    _destroy_pending_qt_objects()


@pytest.fixture(scope="session")
def qapp():
    """A QApplication instance, needed by anything that uses QTimer or QWidget."""
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    yield app
    # Tear down every window while the application still exists, not during shutdown.
    for widget in app.topLevelWidgets():
        widget.hide()
        widget.deleteLater()
    _destroy_pending_qt_objects()


class ManualClock:
    """A clock the test moves by hand."""

    def __init__(self, now: int = NOW):
        self._now = now

    def now(self) -> int:
        return self._now

    def set(self, now: int) -> None:
        self._now = now

    def advance(self, seconds: int) -> None:
        self._now += seconds


@pytest.fixture
def clock() -> ManualClock:
    return ManualClock()


def make_reminder(**overrides) -> Reminder:
    values = {
        "id": 1,
        "title": "Review the paper",
        "due_at": NOW + 3600,
        "status": Status.PENDING,
        "created_at": NOW - 100,
        "updated_at": NOW - 100,
    }
    values.update(overrides)
    return Reminder(**values)


@pytest.fixture
def db(tmp_path):
    from datetime import datetime

    from remindme.storage.database import open_database

    database = open_database(tmp_path / "RemindMe", datetime(2026, 12, 6, 10, 0))
    yield database
    database.close()
