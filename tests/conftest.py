import pytest

from remindme.domain.models import Reminder, Status

NOW = 1_800_000_000  # a fixed "now" (UTC epoch seconds) for deterministic tests


@pytest.fixture(scope="session")
def qapp():
    """A QApplication instance, needed by anything that uses QTimer or QWidget."""
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    yield app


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
