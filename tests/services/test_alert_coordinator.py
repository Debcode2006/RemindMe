import pytest

from remindme.domain.models import EventKind
from remindme.services.alert_coordinator import AlertCoordinator
from remindme.services.reminder_service import ReminderService
from remindme.services.scheduler_core import Reason, SchedulerCore
from remindme.storage.repository import ReminderRepository


class FakePresenter:
    def __init__(self, fail: bool = False):
        self.shown: list[list[int]] = []
        self.fail = fail

    def present(self, reminders):
        if self.fail:
            raise RuntimeError("window could not be shown")
        self.shown.append([r.id for r in reminders])


class Lock:
    def __init__(self):
        self.locked = False

    def __call__(self) -> bool:
        return self.locked


@pytest.fixture
def repo(db):
    return ReminderRepository(db)


@pytest.fixture
def service(repo, clock):
    return ReminderService(repo, clock)


@pytest.fixture
def presenter():
    return FakePresenter()


@pytest.fixture
def lock():
    return Lock()


@pytest.fixture
def coordinator(service, presenter, lock):
    return AlertCoordinator(service, presenter, lock)


@pytest.fixture
def signals(coordinator):
    seen = {"attention": [], "count": []}
    coordinator.attention.connect(lambda rs: seen["attention"].append([r.id for r in rs]))
    coordinator.overdue_count_changed.connect(seen["count"].append)
    return seen


def make_due(service, clock, *titles):
    """Create reminders due in 60 s, then move the clock past them."""
    reminders = [service.create(title, clock.now() + 60) for title in titles]
    clock.advance(120)
    return reminders


class TestPresent:
    def test_shows_records_and_announces_due_reminders(
        self, coordinator, service, repo, clock, presenter, signals
    ):
        a, b = make_due(service, clock, "Call mum", "Pay rent")
        coordinator.present(service.list_overdue())

        assert presenter.shown == [[a.id, b.id]]
        for r in (a, b):
            stored = service.get(r.id)
            assert stored.alerted_for_due_at == stored.due_at
            assert stored.last_surfaced_at == clock.now()
            assert repo.events_for(r.id)[-1].kind is EventKind.ALERTED
        assert signals["attention"] == [[a.id, b.id]]
        assert signals["count"] == [2]

    def test_an_empty_list_does_nothing(self, coordinator, presenter, signals):
        coordinator.present([])
        assert presenter.shown == []
        assert signals == {"attention": [], "count": []}

    def test_a_locked_screen_defers_without_recording(
        self, coordinator, service, clock, presenter, lock, signals
    ):
        (a,) = make_due(service, clock, "Stand-up")
        lock.locked = True
        coordinator.present(service.list_overdue())

        assert presenter.shown == []
        assert service.get(a.id).alerted_for_due_at is None  # still fresh
        assert signals["attention"] == []
        assert signals["count"] == [1]  # tooltip still reflects the overdue reminder

    def test_a_presenter_failure_records_nothing_so_it_is_retried(
        self, service, clock, lock, signals
    ):
        coordinator = AlertCoordinator(service, FakePresenter(fail=True), lock)
        (a,) = make_due(service, clock, "Stand-up")
        coordinator.present(service.list_overdue())
        assert service.get(a.id).alerted_for_due_at is None

    def test_a_reminder_completed_before_recording_is_skipped_quietly(
        self, coordinator, service, clock, presenter
    ):
        a, b = make_due(service, clock, "Call mum", "Pay rent")
        due = service.list_overdue()
        service.complete(a.id)  # acted on between evaluation and display
        coordinator.present(due)
        assert service.get(b.id).alerted_for_due_at is not None


class TestWithSchedulerCore:
    """The coordinator and SchedulerCore together, against a real database."""

    def test_an_alert_is_not_repeated_on_ordinary_ticks(self, coordinator, service, repo, clock):
        make_due(service, clock, "Call mum")
        core = SchedulerCore(repo)
        coordinator.present(core.evaluate(clock.now(), Reason.TICK).present)
        clock.advance(60)
        assert core.evaluate(clock.now(), Reason.TICK).present == []

    def test_a_deferred_alert_is_presented_after_unlock(
        self, coordinator, service, repo, clock, presenter, lock
    ):
        (a,) = make_due(service, clock, "Stand-up")
        core = SchedulerCore(repo)
        lock.locked = True
        coordinator.present(core.evaluate(clock.now(), Reason.TICK).present)
        assert presenter.shown == []

        lock.locked = False
        clock.advance(30)
        coordinator.present(core.evaluate(clock.now(), Reason.UNLOCK).present)
        assert presenter.shown == [[a.id]]

    def test_a_closed_alert_resurfaces_on_unlock_after_thirty_minutes(
        self, coordinator, service, repo, clock, presenter
    ):
        (a,) = make_due(service, clock, "Stand-up")
        core = SchedulerCore(repo)
        coordinator.present(core.evaluate(clock.now(), Reason.TICK).present)

        clock.advance(10 * 60)
        assert core.evaluate(clock.now(), Reason.UNLOCK).present == []  # too soon to nag
        clock.advance(20 * 60)
        coordinator.present(core.evaluate(clock.now(), Reason.UNLOCK).present)
        assert presenter.shown == [[a.id], [a.id]]

    def test_rescheduling_makes_it_fresh_again_for_the_new_time(
        self, coordinator, service, repo, clock, presenter
    ):
        (a,) = make_due(service, clock, "Stand-up")
        core = SchedulerCore(repo)
        coordinator.present(core.evaluate(clock.now(), Reason.TICK).present)
        service.snooze(a.id, 600)
        clock.advance(601)
        coordinator.present(core.evaluate(clock.now(), Reason.TICK).present)
        assert presenter.shown == [[a.id], [a.id]]
