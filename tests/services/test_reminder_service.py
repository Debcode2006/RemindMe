from datetime import datetime

import pytest

from conftest import NOW
from remindme.domain.errors import ReminderNotFound, RuleViolation, Violation
from remindme.domain.models import EventKind, Status
from remindme.services.reminder_service import PURGE_AFTER_SECONDS, ReminderService
from remindme.storage.database import open_database
from remindme.storage.repository import ReminderRepository

DAY = 24 * 3600


@pytest.fixture
def repo(db):
    return ReminderRepository(db)


@pytest.fixture
def service(repo, clock):
    return ReminderService(repo, clock)


@pytest.fixture
def emitted(service):
    events: list[tuple[str, int]] = []
    service.changed.connect(lambda kind, rid: events.append((kind, rid)))
    return events


def kinds(repo, reminder_id) -> list[EventKind]:
    return [e.kind for e in repo.events_for(reminder_id)]


class TestCreate:
    def test_stores_the_reminder_and_its_history(self, service, repo, emitted):
        r = service.create("  Review the paper ", NOW + 3600)
        assert (r.title, r.due_at, r.status) == ("Review the paper", NOW + 3600, Status.PENDING)
        assert service.get(r.id) == r
        assert kinds(repo, r.id) == [EventKind.CREATED]
        assert emitted == [("created", r.id)]

    def test_invalid_input_stores_and_emits_nothing(self, service, emitted):
        with pytest.raises(RuleViolation) as info:
            service.create("   ", NOW + 60)
        assert info.value.code is Violation.EMPTY_TITLE
        with pytest.raises(RuleViolation) as info:
            service.create("x", NOW - 3600)
        assert info.value.code is Violation.DUE_IN_PAST
        assert service.list_upcoming() == [] and emitted == []


class TestLifecycle:
    def test_missed_reminder_stays_pending_and_is_never_auto_completed(self, service, clock):
        r = service.create("Submit report", NOW + 60)
        clock.advance(3 * DAY)
        assert service.get(r.id).status is Status.PENDING
        assert [x.id for x in service.list_overdue()] == [r.id]
        assert service.list_completed() == []

    def test_full_journey_with_history(self, service, repo, clock, emitted):
        r = service.create("Call mentor", NOW + 600)
        clock.advance(700)  # now overdue
        assert [x.id for x in service.list_overdue()] == [r.id]

        service.mark_alerted(r.id)
        assert service.get(r.id).alerted_for_due_at == r.due_at

        service.snooze(r.id, 600)
        snoozed = service.get(r.id)
        assert snoozed.due_at == clock.now() + 600
        assert snoozed.alerted_for_due_at is None  # eligible for a fresh alert
        assert service.list_overdue() == []

        service.complete(r.id)
        assert [x.id for x in service.list_completed()] == [r.id]
        assert service.list_upcoming() == []

        service.reopen(r.id, clock.now() + 3600)
        assert service.get(r.id).status is Status.PENDING

        service.delete(r.id)
        assert service.list_upcoming() == []
        service.restore(r.id)
        assert service.get(r.id).status is Status.PENDING

        assert kinds(repo, r.id) == [
            EventKind.CREATED,
            EventKind.ALERTED,
            EventKind.SNOOZED,
            EventKind.COMPLETED,
            EventKind.REOPENED,
            EventKind.DELETED,
            EventKind.RESTORED,
        ]
        assert [k for k, _ in emitted] == [e.value for e in kinds(repo, r.id)]

    def test_snooze_and_reschedule_record_old_and_new_times(self, service, repo, clock):
        r = service.create("a", NOW + 600)
        service.reschedule(r.id, NOW + 1200)
        service.snooze(r.id, 300)
        events = repo.events_for(r.id)
        assert (events[1].kind, events[1].old_due_at, events[1].new_due_at) == (
            EventKind.RESCHEDULED,
            NOW + 600,
            NOW + 1200,
        )
        assert (events[2].kind, events[2].old_due_at, events[2].new_due_at) == (
            EventKind.SNOOZED,
            NOW + 1200,
            NOW + 300,
        )

    def test_update_title_and_time(self, service, repo):
        r = service.create("a", NOW + 600)
        updated = service.update(r.id, title="b", due_at=NOW + 900)
        assert (updated.title, updated.due_at) == ("b", NOW + 900)
        assert kinds(repo, r.id)[-1] is EventKind.EDITED

    def test_rule_violations_surface_unchanged_and_leave_no_trace(self, service, repo, emitted):
        r = service.create("a", NOW + 600)
        emitted.clear()
        service.complete(r.id)
        emitted.clear()
        with pytest.raises(RuleViolation) as info:
            service.complete(r.id)
        assert info.value.code is Violation.NOT_PENDING
        assert emitted == []
        assert kinds(repo, r.id).count(EventKind.COMPLETED) == 1


class TestNotFound:
    def test_get_and_every_command(self, service):
        with pytest.raises(ReminderNotFound):
            service.get(404)
        for command in (
            lambda: service.complete(404),
            lambda: service.delete(404),
            lambda: service.restore(404),
            lambda: service.snooze(404, 60),
            lambda: service.reschedule(404, NOW + 60),
            lambda: service.update(404, title="x"),
        ):
            with pytest.raises(ReminderNotFound):
                command()


class TestAtomicity:
    def test_a_failure_while_recording_history_rolls_the_change_back(
        self, service, repo, monkeypatch, emitted
    ):
        r = service.create("a", NOW + 600)
        emitted.clear()

        def broken(*args, **kwargs):
            raise RuntimeError("disk full")

        monkeypatch.setattr(repo, "add_event", broken)
        with pytest.raises(RuntimeError):
            service.complete(r.id)
        monkeypatch.undo()

        assert service.get(r.id).status is Status.PENDING
        assert kinds(repo, r.id) == [EventKind.CREATED]
        assert emitted == []

    def test_a_failed_create_leaves_no_reminder_behind(self, service, repo, monkeypatch):
        def broken(*args, **kwargs):
            raise RuntimeError("disk full")

        monkeypatch.setattr(repo, "add_event", broken)
        with pytest.raises(RuntimeError):
            service.create("a", NOW + 600)
        monkeypatch.undo()
        assert service.list_upcoming() == []


class TestPurge:
    def test_removes_only_reminders_deleted_more_than_30_days_ago(self, service, clock):
        r = service.create("a", NOW + 600)
        service.delete(r.id)
        clock.advance(PURGE_AFTER_SECONDS - 1)
        assert service.purge_deleted() == 0
        clock.advance(2)
        assert service.purge_deleted() == 1
        with pytest.raises(ReminderNotFound):
            service.get(r.id)

    def test_undo_still_works_before_the_purge_window(self, service, clock):
        r = service.create("a", NOW + 600)
        service.delete(r.id)
        clock.advance(10 * DAY)
        assert service.purge_deleted() == 0
        assert service.restore(r.id).status is Status.PENDING


class TestPersistence:
    def test_reminders_survive_closing_and_reopening_the_database(self, tmp_path, clock):
        data_dir = tmp_path / "RemindMe"
        first = open_database(data_dir, datetime(2026, 12, 6, 10, 0))
        service = ReminderService(ReminderRepository(first), clock)
        kept = service.create("Survives restart", NOW + 600)
        done = service.create("Already done", NOW + 700)
        service.complete(done.id)
        first.close()

        second = open_database(data_dir, datetime(2026, 12, 6, 11, 0))
        service = ReminderService(ReminderRepository(second), clock)
        assert [r.id for r in service.list_upcoming()] == [kept.id]
        assert [r.id for r in service.list_completed()] == [done.id]
        second.close()
