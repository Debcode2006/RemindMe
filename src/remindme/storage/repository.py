"""Reads and writes reminders and settings. No business rules; callers own the transaction."""

import sqlite3

from remindme.domain.errors import ReminderNotFound
from remindme.domain.models import EventKind, Reminder, ReminderEvent, Status
from remindme.storage.database import Database

_COLUMNS = (
    "id, title, due_at, status, created_at, updated_at, completed_at, deleted_at, "
    "prev_status, alerted_for_due_at, last_surfaced_at, recurrence"
)


def _reminder(row: sqlite3.Row) -> Reminder:
    return Reminder(
        id=row["id"],
        title=row["title"],
        due_at=row["due_at"],
        status=Status(row["status"]),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        completed_at=row["completed_at"],
        deleted_at=row["deleted_at"],
        prev_status=Status(row["prev_status"]) if row["prev_status"] else None,
        alerted_for_due_at=row["alerted_for_due_at"],
        last_surfaced_at=row["last_surfaced_at"],
        recurrence=row["recurrence"],
    )


class ReminderRepository:
    def __init__(self, db: Database):
        self._db = db
        self._conn = db.conn

    def transaction(self):
        return self._db.transaction()

    # -- writes ---------------------------------------------------------------------------

    def add(self, title: str, due_at: int, now: int) -> Reminder:
        cursor = self._conn.execute(
            "INSERT INTO reminders (title, due_at, status, created_at, updated_at) "
            "VALUES (?, ?, 'pending', ?, ?)",
            (title, due_at, now, now),
        )
        return self.get(cursor.lastrowid)

    def save(self, reminder: Reminder) -> None:
        cursor = self._conn.execute(
            "UPDATE reminders SET title = ?, due_at = ?, status = ?, updated_at = ?, "
            "completed_at = ?, deleted_at = ?, prev_status = ?, alerted_for_due_at = ?, "
            "last_surfaced_at = ?, recurrence = ? WHERE id = ?",
            (
                reminder.title,
                reminder.due_at,
                reminder.status.value,
                reminder.updated_at,
                reminder.completed_at,
                reminder.deleted_at,
                reminder.prev_status.value if reminder.prev_status else None,
                reminder.alerted_for_due_at,
                reminder.last_surfaced_at,
                reminder.recurrence,
                reminder.id,
            ),
        )
        if cursor.rowcount == 0:
            raise ReminderNotFound(reminder.id)

    def add_event(
        self,
        reminder_id: int,
        kind: EventKind,
        at: int,
        old_due_at: int | None = None,
        new_due_at: int | None = None,
    ) -> None:
        self._conn.execute(
            "INSERT INTO reminder_events (reminder_id, kind, at, old_due_at, new_due_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (reminder_id, kind.value, at, old_due_at, new_due_at),
        )

    def purge_deleted(self, deleted_before: int) -> int:
        """Permanently remove soft-deleted reminders (their events cascade). Returns the count."""
        cursor = self._conn.execute(
            "DELETE FROM reminders WHERE status = 'deleted' AND deleted_at < ?",
            (deleted_before,),
        )
        return cursor.rowcount

    # -- reads ----------------------------------------------------------------------------

    def get(self, reminder_id: int) -> Reminder | None:
        row = self._conn.execute(
            f"SELECT {_COLUMNS} FROM reminders WHERE id = ?", (reminder_id,)
        ).fetchone()
        return _reminder(row) if row else None

    def pending_due(self, now: int) -> list[Reminder]:
        """Pending reminders whose time has come (overdue), oldest first."""
        rows = self._conn.execute(
            f"SELECT {_COLUMNS} FROM reminders "
            "WHERE status = 'pending' AND due_at <= ? ORDER BY due_at, id",
            (now,),
        ).fetchall()
        return [_reminder(r) for r in rows]

    def list_upcoming(self, now: int) -> list[Reminder]:
        rows = self._conn.execute(
            f"SELECT {_COLUMNS} FROM reminders "
            "WHERE status = 'pending' AND due_at > ? ORDER BY due_at, id",
            (now,),
        ).fetchall()
        return [_reminder(r) for r in rows]

    def earliest_pending_due_after(self, now: int) -> int | None:
        row = self._conn.execute(
            "SELECT MIN(due_at) FROM reminders WHERE status = 'pending' AND due_at > ?",
            (now,),
        ).fetchone()
        return row[0]

    def list_completed(self, limit: int = 200, offset: int = 0) -> list[Reminder]:
        rows = self._conn.execute(
            f"SELECT {_COLUMNS} FROM reminders WHERE status = 'completed' "
            "ORDER BY completed_at DESC, id DESC LIMIT ? OFFSET ?",
            (limit, offset),
        ).fetchall()
        return [_reminder(r) for r in rows]

    def events_for(self, reminder_id: int) -> list[ReminderEvent]:
        rows = self._conn.execute(
            "SELECT id, reminder_id, kind, at, old_due_at, new_due_at FROM reminder_events "
            "WHERE reminder_id = ? ORDER BY id",
            (reminder_id,),
        ).fetchall()
        return [
            ReminderEvent(
                r["id"],
                r["reminder_id"],
                EventKind(r["kind"]),
                r["at"],
                r["old_due_at"],
                r["new_due_at"],
            )
            for r in rows
        ]


class SettingsRepository:
    """The key/value `settings` table."""

    def __init__(self, db: Database):
        self._conn = db.conn

    def get(self, key: str) -> str | None:
        row = self._conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else None

    def set(self, key: str, value: str) -> None:
        self._conn.execute(
            "INSERT INTO settings (key, value) VALUES (?, ?) "
            "ON CONFLICT (key) DO UPDATE SET value = excluded.value",
            (key, value),
        )
