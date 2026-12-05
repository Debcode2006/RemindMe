"""Backups: daily snapshots, pre-migration snapshots, and the list of restore candidates."""

import contextlib
import logging
import os
import sqlite3
from datetime import datetime
from pathlib import Path

log = logging.getLogger(__name__)

DAILY_PREFIX = "daily-"
PREMIGRATE_PREFIX = "premigrate-"
KEEP_DAILY = 7
KEEP_PREMIGRATE = 5


def snapshot(conn: sqlite3.Connection, destination: Path) -> None:
    """Write a consistent single-file copy of the database, atomically."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    partial = destination.with_suffix(".tmp")
    partial.unlink(missing_ok=True)
    target = sqlite3.connect(partial)
    try:
        conn.backup(target)
        target.execute("PRAGMA journal_mode=DELETE")
    finally:
        target.close()
    os.replace(partial, destination)


def daily_backup(conn: sqlite3.Connection, backups_dir: Path, now: datetime) -> Path | None:
    """Create today's backup if it does not exist yet, then prune old ones."""
    path = backups_dir / f"{DAILY_PREFIX}{now:%Y%m%d}.db"
    created = None
    if not path.exists():
        snapshot(conn, path)
        created = path
    prune(backups_dir)
    return created


def premigrate_backup(
    conn: sqlite3.Connection, backups_dir: Path, from_version: int, now: datetime
) -> Path:
    path = backups_dir / f"{PREMIGRATE_PREFIX}v{from_version}-{now:%Y%m%d-%H%M%S}.db"
    snapshot(conn, path)
    prune(backups_dir)
    return path


def prune(backups_dir: Path) -> None:
    for prefix, keep in ((DAILY_PREFIX, KEEP_DAILY), (PREMIGRATE_PREFIX, KEEP_PREMIGRATE)):
        files = sorted(backups_dir.glob(f"{prefix}*.db"), reverse=True)  # names sort by date
        for old in files[keep:]:
            with contextlib.suppress(OSError):
                old.unlink()
                log.info("pruned old backup %s", old.name)


def candidates(backups_dir: Path) -> list[Path]:
    """Backups to try when restoring, newest first."""
    if not backups_dir.exists():
        return []
    files = [p for p in backups_dir.glob("*.db") if p.is_file()]
    return sorted(files, key=lambda p: p.stat().st_mtime, reverse=True)
