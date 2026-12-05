"""Schema migrations. The schema version is stored in SQLite's `PRAGMA user_version`."""

import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from remindme.storage import backup
from remindme.storage.errors import DatabaseTooNew


@dataclass(frozen=True, slots=True)
class Migration:
    version: int
    sql: str


_V1 = """
CREATE TABLE reminders (
  id                 INTEGER PRIMARY KEY,
  title              TEXT    NOT NULL CHECK (length(title) BETWEEN 1 AND 500),
  due_at             INTEGER NOT NULL,
  status             TEXT    NOT NULL DEFAULT 'pending'
                     CHECK (status IN ('pending','completed','deleted')),
  created_at         INTEGER NOT NULL,
  updated_at         INTEGER NOT NULL,
  completed_at       INTEGER,
  deleted_at         INTEGER,
  prev_status        TEXT,
  alerted_for_due_at INTEGER,
  last_surfaced_at   INTEGER,
  recurrence         TEXT
);
CREATE INDEX idx_pending_due ON reminders(due_at)       WHERE status = 'pending';
CREATE INDEX idx_completed   ON reminders(completed_at) WHERE status = 'completed';
CREATE INDEX idx_deleted     ON reminders(deleted_at)   WHERE status = 'deleted';

CREATE TABLE reminder_events (
  id          INTEGER PRIMARY KEY,
  reminder_id INTEGER NOT NULL REFERENCES reminders(id) ON DELETE CASCADE,
  kind        TEXT    NOT NULL,
  at          INTEGER NOT NULL,
  old_due_at  INTEGER,
  new_due_at  INTEGER
);
CREATE INDEX idx_events_reminder ON reminder_events(reminder_id);

CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""

MIGRATIONS: tuple[Migration, ...] = (Migration(1, _V1),)


def schema_version(conn: sqlite3.Connection) -> int:
    return conn.execute("PRAGMA user_version").fetchone()[0]


def migrate(
    conn: sqlite3.Connection,
    backups_dir: Path,
    now: datetime,
    migrations: Sequence[Migration] = MIGRATIONS,
) -> int:
    """Bring the database up to the latest schema. Returns the resulting version.

    An existing database is backed up first. Each migration runs in its own transaction, so a
    failure leaves the schema at the last completed version.
    """
    latest = migrations[-1].version
    current = schema_version(conn)
    if current > latest:
        raise DatabaseTooNew(current, latest)
    if current == latest:
        return current
    if current > 0:
        backup.premigrate_backup(conn, backups_dir, current, now)

    for step in migrations:
        if step.version <= current:
            continue
        try:
            conn.executescript(
                f"BEGIN IMMEDIATE;\n{step.sql}\nPRAGMA user_version = {step.version};\nCOMMIT;"
            )
        except Exception:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
    return latest
