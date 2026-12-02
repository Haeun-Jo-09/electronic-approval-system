"""Consistent, private SQLite snapshots of the approval database."""
import os
import sqlite3
import tempfile
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import db

KST = timezone(timedelta(hours=9))


def _copy_database(source, destination):
    # Opening in read-only mode avoids making an empty database on a bad path.
    uri = source.resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as live, closing(sqlite3.connect(destination)) as copy:
        live.backup(copy, pages=256)
        # Publish a single self-contained file, including pages committed to the live WAL.
        copy.execute("PRAGMA journal_mode=DELETE")
        if (copy.execute("PRAGMA integrity_check").fetchall() != [("ok",)]
                or copy.execute("PRAGMA foreign_key_check").fetchone() is not None):
            raise RuntimeError("백업 무결성 확인 실패")


def snapshot(destination):
    """Publish a verified snapshot, preserving any existing destination."""
    target = Path(destination)
    if target.exists():
        raise FileExistsError(target)
    fd, name = tempfile.mkstemp(prefix=f".{target.name}.", suffix=".partial", dir=target.parent)
    os.close(fd)
    temp = Path(name)
    try:
        _copy_database(db.path(), temp)
        # Windows requires a writable handle when flushing the file to disk.
        with temp.open("r+b") as backup_file:
            os.fsync(backup_file.fileno())
        # Both operations atomically publish an existing file and reject name collisions.
        if os.name == "nt":
            temp.rename(target)
        else:
            os.link(temp, target)
            directory = os.open(target.parent, os.O_RDONLY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
    finally:
        temp.unlink(missing_ok=True)
    return target


def daily(at=None):
    """Take the first snapshot of this Seoul calendar day; later ticks are no-ops."""
    source = db.path()
    destination = Path(os.getenv("DICS_BACKUP_DIR") or source.parent / "backups")
    destination.mkdir(mode=0o700, exist_ok=True, parents=True)
    day = datetime.fromtimestamp(db.now() if at is None else at, KST).date()
    target = destination / f"{source.stem}-{day.isoformat()}.sqlite3"
    try:
        return snapshot(target)
    except FileExistsError:
        # Another service worker may already have published today's snapshot.
        return None
