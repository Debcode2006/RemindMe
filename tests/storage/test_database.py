import sqlite3
from datetime import datetime, timedelta

import pytest

from remindme.storage import backup
from remindme.storage.database import BACKUP_DIR, DB_NAME, is_healthy, open_database, recover
from remindme.storage.errors import DatabaseCorrupt, DatabaseTooNew, DatabaseUnavailable
from remindme.storage.migrations import MIGRATIONS, Migration

NOW = datetime(2026, 12, 6, 10, 0, 0)


@pytest.fixture
def data_dir(tmp_path):
    return tmp_path / "RemindMe"


def tables(conn) -> set[str]:
    rows = conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
    return {r["name"] for r in rows}


class TestOpen:
    def test_creates_the_schema_in_a_new_directory(self, data_dir):
        db = open_database(data_dir, NOW)
        assert (data_dir / DB_NAME).exists()
        assert db.version == MIGRATIONS[-1].version
        assert {"reminders", "reminder_events", "settings"} <= tables(db.conn)
        db.close()

    def test_connection_settings(self, data_dir):
        db = open_database(data_dir, NOW)
        pragma = lambda name: db.conn.execute(f"PRAGMA {name}").fetchone()[0]  # noqa: E731
        assert pragma("journal_mode") == "wal"
        assert pragma("foreign_keys") == 1
        assert pragma("synchronous") == 2  # FULL
        db.close()

    def test_reopening_keeps_data_and_does_not_migrate_again(self, data_dir):
        db = open_database(data_dir, NOW)
        db.conn.execute("INSERT INTO settings VALUES ('k', 'v')")
        db.close()
        db = open_database(data_dir, NOW)
        assert db.conn.execute("SELECT value FROM settings WHERE key='k'").fetchone()[0] == "v"
        assert list((data_dir / BACKUP_DIR).glob("premigrate-*")) == []
        db.close()

    def test_a_database_from_a_newer_app_is_refused(self, data_dir):
        db = open_database(data_dir, NOW)
        db.conn.execute("PRAGMA user_version = 99")
        db.close()
        with pytest.raises(DatabaseTooNew) as info:
            open_database(data_dir, NOW)
        assert info.value.found == 99


class TestTransactions:
    def test_commit(self, data_dir):
        db = open_database(data_dir, NOW)
        with db.transaction():
            db.conn.execute("INSERT INTO settings VALUES ('a', '1')")
        assert db.conn.execute("SELECT COUNT(*) FROM settings").fetchone()[0] == 1
        db.close()

    def test_exception_rolls_everything_back(self, data_dir):
        db = open_database(data_dir, NOW)
        with pytest.raises(RuntimeError), db.transaction():
            db.conn.execute("INSERT INTO settings VALUES ('a', '1')")
            raise RuntimeError("boom")
        assert db.conn.execute("SELECT COUNT(*) FROM settings").fetchone()[0] == 0
        db.close()

    def test_nested_use_joins_the_outer_transaction(self, data_dir):
        db = open_database(data_dir, NOW)
        with pytest.raises(RuntimeError), db.transaction():
            with db.transaction():
                db.conn.execute("INSERT INTO settings VALUES ('a', '1')")
            db.conn.execute("INSERT INTO settings VALUES ('b', '2')")
            raise RuntimeError("boom")
        assert db.conn.execute("SELECT COUNT(*) FROM settings").fetchone()[0] == 0
        db.close()

    def test_usable_again_after_a_failed_transaction(self, data_dir):
        db = open_database(data_dir, NOW)
        with pytest.raises(RuntimeError), db.transaction():
            raise RuntimeError("boom")
        with db.transaction():
            db.conn.execute("INSERT INTO settings VALUES ('a', '1')")
        assert db.conn.execute("SELECT COUNT(*) FROM settings").fetchone()[0] == 1
        db.close()


V2 = Migration(2, "ALTER TABLE reminders ADD COLUMN note TEXT;")


class TestMigrations:
    def test_upgrade_backs_up_first_and_applies_the_new_step(self, data_dir):
        db = open_database(data_dir, NOW)
        db.conn.execute("INSERT INTO settings VALUES ('keep', 'me')")
        db.close()

        later = NOW + timedelta(days=1)
        db = open_database(data_dir, later, migrations=(*MIGRATIONS, V2))
        assert db.version == 2
        columns = [r["name"] for r in db.conn.execute("PRAGMA table_info(reminders)")]
        assert "note" in columns
        db.close()

        saved = list((data_dir / BACKUP_DIR).glob("premigrate-v1-*.db"))
        assert len(saved) == 1
        old = sqlite3.connect(saved[0])
        assert old.execute("PRAGMA user_version").fetchone()[0] == 1
        assert old.execute("SELECT value FROM settings WHERE key='keep'").fetchone()[0] == "me"
        old.close()

    def test_a_failing_step_changes_nothing(self, data_dir):
        db = open_database(data_dir, NOW)
        db.close()
        broken = Migration(2, "ALTER TABLE reminders ADD COLUMN note TEXT; SELECT * FROM missing;")
        with pytest.raises(sqlite3.OperationalError):
            open_database(data_dir, NOW + timedelta(days=1), migrations=(*MIGRATIONS, broken))
        db = open_database(data_dir, NOW + timedelta(days=1))
        assert db.version == 1
        columns = [r["name"] for r in db.conn.execute("PRAGMA table_info(reminders)")]
        assert "note" not in columns
        db.close()


class TestBackups:
    def test_one_daily_backup_per_day(self, data_dir):
        open_database(data_dir, NOW).close()
        open_database(data_dir, NOW + timedelta(hours=3)).close()
        assert [p.name for p in (data_dir / BACKUP_DIR).glob("daily-*.db")] == ["daily-20261206.db"]

    def test_only_the_newest_daily_backups_are_kept(self, data_dir):
        for day in range(10):
            open_database(data_dir, NOW + timedelta(days=day)).close()
        names = sorted(p.name for p in (data_dir / BACKUP_DIR).glob("daily-*.db"))
        assert len(names) == backup.KEEP_DAILY
        assert names[-1] == "daily-20261215.db"

    def test_backup_contains_the_data(self, data_dir):
        db = open_database(data_dir, NOW)
        db.conn.execute("INSERT INTO settings VALUES ('x', 'y')")
        backup.snapshot(db.conn, data_dir / "copy.db")
        db.close()
        copy = sqlite3.connect(data_dir / "copy.db")
        assert copy.execute("SELECT value FROM settings").fetchone()[0] == "y"
        copy.close()


def damage(path):
    path.write_bytes(b"this is not a sqlite database" * 20)
    for suffix in ("-wal", "-shm"):
        path.with_name(path.name + suffix).unlink(missing_ok=True)


class TestRecovery:
    def make_with_backup(self, data_dir):
        db = open_database(data_dir, NOW)
        db.conn.execute("INSERT INTO settings VALUES ('precious', 'data')")
        db.close()
        # A backup taken after the insert, as a later daily backup would be.
        conn = sqlite3.connect(data_dir / DB_NAME)
        backup.snapshot(conn, data_dir / BACKUP_DIR / "daily-20261207.db")
        conn.close()

    def test_damaged_database_is_replaced_by_the_newest_healthy_backup(self, data_dir):
        self.make_with_backup(data_dir)
        damage(data_dir / DB_NAME)
        db = open_database(data_dir, NOW + timedelta(days=2))
        assert db.conn.execute("SELECT value FROM settings WHERE key='precious'").fetchone()[0] == (
            "data"
        )
        db.close()
        kept = list(data_dir.glob("remindme.corrupt-*.db"))
        assert len(kept) == 1  # the damaged file is preserved, not deleted

    def test_no_healthy_backup_leaves_the_file_untouched_and_raises(self, data_dir):
        data_dir.mkdir(parents=True)
        damage(data_dir / DB_NAME)
        before = (data_dir / DB_NAME).read_bytes()
        with pytest.raises(DatabaseCorrupt):
            open_database(data_dir, NOW)
        assert (data_dir / DB_NAME).read_bytes() == before
        assert list(data_dir.glob("remindme.corrupt-*")) == []

    def test_damaged_backups_are_skipped(self, data_dir):
        self.make_with_backup(data_dir)
        newest = data_dir / BACKUP_DIR / "daily-20261208.db"
        damage(newest)
        damage(data_dir / DB_NAME)
        used = recover(data_dir / DB_NAME, data_dir / BACKUP_DIR, NOW)
        assert used.name == "daily-20261207.db"

    def test_health_check(self, data_dir):
        db = open_database(data_dir, NOW)
        db.close()
        assert is_healthy(data_dir / DB_NAME)
        damage(data_dir / DB_NAME)
        assert not is_healthy(data_dir / DB_NAME)

    def test_a_locked_database_is_unavailable_not_corrupt(self, tmp_path):
        path = tmp_path / "locked.db"
        holder = sqlite3.connect(path, isolation_level=None)
        holder.execute("CREATE TABLE t (x)")
        holder.execute("BEGIN EXCLUSIVE")
        try:
            with pytest.raises(DatabaseUnavailable):
                is_healthy(path, timeout=0.1)
        finally:
            holder.execute("ROLLBACK")
            holder.close()
