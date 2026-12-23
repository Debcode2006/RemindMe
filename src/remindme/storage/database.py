"""Opening the database: connection settings, integrity check, recovery, migration, backups."""

import contextlib
import logging
import os
import shutil
import sqlite3
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from remindme.storage import backup
from remindme.storage.errors import DatabaseCorrupt, DatabaseUnavailable
from remindme.storage.migrations import MIGRATIONS, Migration, migrate, schema_version

log = logging.getLogger(__name__)

DB_NAME = "remindme.db"
BACKUP_DIR = "backups"


def default_data_dir() -> Path:
    """`%LOCALAPPDATA%\\RemindMe` (never next to the executable)."""
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(base) / "RemindMe"


def connect(path: Path | str) -> sqlite3.Connection:
    # isolation_level=None: we issue BEGIN/COMMIT ourselves (see Database.transaction).
    conn = sqlite3.connect(path, isolation_level=None, timeout=5.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=FULL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=5000")
    conn.execute("PRAGMA wal_autocheckpoint=100")  # keeps the side file near 400 KB, not 4 MB
    return conn


class Database:
    def __init__(self, conn: sqlite3.Connection, path: Path | str):
        self.conn = conn
        self.path = path
        self.restored_from: Path | None = None  # the backup used, if the file was damaged
        self._depth = 0

    @property
    def version(self) -> int:
        return schema_version(self.conn)

    @contextmanager
    def transaction(self) -> Iterator[None]:
        """One atomic unit of work. Nested use joins the outer transaction."""
        if self._depth:
            self._depth += 1
            try:
                yield
            finally:
                self._depth -= 1
            return
        self.conn.execute("BEGIN IMMEDIATE")
        self._depth = 1
        try:
            yield
        except BaseException:
            self.conn.execute("ROLLBACK")
            raise
        else:
            self.conn.execute("COMMIT")
        finally:
            self._depth = 0

    def close(self) -> None:
        self.conn.close()


def is_healthy(path: Path, timeout: float = 5.0) -> bool:
    """True if the file is a readable database passing SQLite's quick integrity check.

    A locked or inaccessible file is not corruption: that raises DatabaseUnavailable instead.
    """
    conn = sqlite3.connect(path, timeout=timeout)
    try:
        row = conn.execute("PRAGMA quick_check").fetchone()
        return row is not None and row[0] == "ok"
    except sqlite3.OperationalError as exc:
        raise DatabaseUnavailable(str(exc)) from exc
    except sqlite3.DatabaseError:
        return False
    finally:
        conn.close()


def _move_aside(db_path: Path, now: datetime) -> Path:
    quarantined = db_path.with_name(f"remindme.corrupt-{now:%Y%m%d-%H%M%S}.db")
    for suffix in ("", "-wal", "-shm"):  # stale WAL files must not attach to the restored copy
        source = Path(f"{db_path}{suffix}")
        if source.exists():
            source.replace(Path(f"{quarantined}{suffix}"))
    return quarantined


def recover(db_path: Path, backups_dir: Path, now: datetime) -> Path:
    """Replace a damaged database with the newest healthy backup. Returns the backup used.

    The damaged file is kept next to the database as `remindme.corrupt-<time>.db`. If no healthy
    backup exists nothing is touched and DatabaseCorrupt is raised.
    """
    for candidate in backup.candidates(backups_dir):
        if is_healthy(candidate):
            quarantined = _move_aside(db_path, now)
            shutil.copy2(candidate, db_path)
            log.warning(
                "database restored from %s; damaged file kept as %s", candidate, quarantined
            )
            return candidate
    raise DatabaseCorrupt(db_path)


def open_database(
    data_dir: Path,
    now: datetime | None = None,
    migrations: Sequence[Migration] = MIGRATIONS,
) -> Database:
    """Open (creating if needed) the reminder database in `data_dir`, ready to use."""
    now = now or datetime.now()
    data_dir.mkdir(parents=True, exist_ok=True)
    db_path = data_dir / DB_NAME
    backups_dir = data_dir / BACKUP_DIR

    restored_from = None
    if db_path.exists() and not is_healthy(db_path):
        restored_from = recover(db_path, backups_dir, now)

    try:
        conn = connect(db_path)
    except sqlite3.OperationalError as exc:
        raise DatabaseUnavailable(str(exc)) from exc
    db = Database(conn, db_path)
    db.restored_from = restored_from
    try:
        migrate(conn, backups_dir, now, migrations)
        try:
            backup.daily_backup(conn, backups_dir, now)
        except (OSError, sqlite3.Error):
            log.exception("daily backup failed; continuing")
    except Exception:
        with contextlib.suppress(sqlite3.Error):
            conn.close()
        raise
    return db
