import sqlite3
from dataclasses import replace

import pytest

from conftest import NOW
from remindme.domain.errors import ReminderNotFound
from remindme.domain.models import EventKind, Status
from remindme.storage.repository import ReminderRepository


@pytest.fixture
def repo(db):
    return ReminderRepository(db)


def add(repo, title, due_in, now=NOW):
    return repo.add(title, now + due_in, now)


class TestAddAndGet:
    def test_add_returns_the_stored_reminder(self, repo):
        r = repo.add("Call mentor", NOW + 600, NOW)
        assert r.id > 0
        assert (r.title, r.due_at, r.status) == ("Call mentor", NOW + 600, Status.PENDING)
        assert (r.created_at, r.updated_at) == (NOW, NOW)
        assert repo.get(r.id) == r

    def test_get_unknown_id(self, repo):
        assert repo.get(12345) is None

    def test_unicode_round_trip(self, repo):
        r = add(repo, "सुबह की बैठक ☕", 60)
        assert repo.get(r.id).title == "सुबह की बैठक ☕"

    def test_sql_metacharacters_are_just_text(self, repo):
        nasty = "x'); DROP TABLE reminders; --"
        r = add(repo, nasty, 60)
        assert repo.get(r.id).title == nasty
        assert repo.get(r.id) is not None


class TestSave:
    def test_persists_every_field(self, repo):
        r = add(repo, "a", 60)
        changed = replace(
            r,
            title="b",
            due_at=NOW + 999,
            status=Status.DELETED,
            updated_at=NOW + 5,
            completed_at=NOW + 1,
            deleted_at=NOW + 2,
            prev_status=Status.COMPLETED,
            alerted_for_due_at=NOW + 3,
            last_surfaced_at=NOW + 4,
            recurrence="FREQ=DAILY",
        )
        repo.save(changed)
        assert repo.get(r.id) == changed

    def test_unknown_reminder(self, repo):
        r = add(repo, "a", 60)
        repo.save(r)
        with pytest.raises(ReminderNotFound):
            repo.save(replace(r, id=999))


class TestQueries:
    def test_pending_due_includes_the_boundary_and_orders_by_time(self, repo):
        late = add(repo, "late", -50)
        exact = add(repo, "exact", 0)
        later = add(repo, "later", -10)
        add(repo, "future", 1)
        assert [r.id for r in repo.pending_due(NOW)] == [late.id, later.id, exact.id]

    def test_earliest_after_is_strictly_in_the_future(self, repo):
        add(repo, "overdue", -100)
        add(repo, "now", 0)
        soon = add(repo, "soon", 30)
        add(repo, "later", 300)
        assert repo.earliest_pending_due_after(NOW) == soon.due_at

    def test_earliest_after_with_nothing_pending(self, repo):
        assert repo.earliest_pending_due_after(NOW) is None

    def test_upcoming_excludes_due_and_non_pending(self, repo):
        add(repo, "overdue", -5)
        a = add(repo, "a", 20)
        b = add(repo, "b", 10)
        done = add(repo, "done", 15)
        repo.save(replace(done, status=Status.COMPLETED, completed_at=NOW))
        gone = add(repo, "gone", 25)
        repo.save(replace(gone, status=Status.DELETED, deleted_at=NOW))
        assert [r.id for r in repo.list_upcoming(NOW)] == [b.id, a.id]

    def test_pending_queries_ignore_completed_and_deleted(self, repo):
        done = add(repo, "done", -5)
        repo.save(replace(done, status=Status.COMPLETED, completed_at=NOW))
        gone = add(repo, "gone", -5)
        repo.save(replace(gone, status=Status.DELETED, deleted_at=NOW))
        assert repo.pending_due(NOW) == []

    def test_completed_newest_first_with_paging(self, repo):
        ids = []
        for i in range(5):
            r = add(repo, f"r{i}", 60)
            repo.save(replace(r, status=Status.COMPLETED, completed_at=NOW + i))
            ids.append(r.id)
        assert [r.id for r in repo.list_completed(limit=3)] == ids[::-1][:3]
        assert [r.id for r in repo.list_completed(limit=3, offset=3)] == ids[::-1][3:]


class TestEvents:
    def test_recorded_in_order_with_their_details(self, repo):
        r = add(repo, "a", 60)
        repo.add_event(r.id, EventKind.CREATED, NOW, None, r.due_at)
        repo.add_event(r.id, EventKind.RESCHEDULED, NOW + 1, r.due_at, r.due_at + 600)
        events = repo.events_for(r.id)
        assert [e.kind for e in events] == [EventKind.CREATED, EventKind.RESCHEDULED]
        assert (events[1].old_due_at, events[1].new_due_at) == (r.due_at, r.due_at + 600)

    def test_cannot_reference_a_missing_reminder(self, repo):
        with pytest.raises(sqlite3.IntegrityError):
            repo.add_event(999, EventKind.CREATED, NOW)


class TestPurge:
    def test_removes_old_deleted_reminders_and_their_events(self, repo):
        old = add(repo, "old", 60)
        repo.save(replace(old, status=Status.DELETED, deleted_at=NOW - 100))
        repo.add_event(old.id, EventKind.DELETED, NOW - 100)
        recent = add(repo, "recent", 60)
        repo.save(replace(recent, status=Status.DELETED, deleted_at=NOW))
        live = add(repo, "live", 60)

        assert repo.purge_deleted(NOW - 50) == 1
        assert repo.get(old.id) is None
        assert repo.events_for(old.id) == []
        assert repo.get(recent.id) is not None
        assert repo.get(live.id) is not None


class TestDatabaseConstraints:
    def test_blank_and_oversized_titles_are_rejected_by_the_schema(self, repo):
        with pytest.raises(sqlite3.IntegrityError):
            repo.add("", NOW, NOW)
        with pytest.raises(sqlite3.IntegrityError):
            repo.add("x" * 501, NOW, NOW)

    def test_unknown_status_is_rejected_by_the_schema(self, db):
        with pytest.raises(sqlite3.IntegrityError):
            db.conn.execute(
                "INSERT INTO reminders (title, due_at, status, created_at, updated_at) "
                "VALUES ('x', 1, 'bogus', 1, 1)"
            )


class TestIndexUse:
    @pytest.mark.parametrize(
        "sql",
        [
            "SELECT * FROM reminders WHERE status = 'pending' AND due_at <= 5 ORDER BY due_at, id",
            "SELECT MIN(due_at) FROM reminders WHERE status = 'pending' AND due_at > 5",
        ],
    )
    def test_scheduler_queries_use_the_partial_index(self, db, sql):
        plan = " ".join(str(tuple(r)) for r in db.conn.execute("EXPLAIN QUERY PLAN " + sql))
        assert "idx_pending_due" in plan
