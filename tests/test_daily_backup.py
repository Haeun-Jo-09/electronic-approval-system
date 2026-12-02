import os
import sqlite3
import stat
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from approval import backups, db


class DailyBackup(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.source = Path(tmp.name) / "live.sqlite3"
        self.destination = Path(tmp.name) / "snapshots"
        env = patch.dict(os.environ, {"DICS_DB": str(self.source), "DICS_BACKUP_DIR": str(self.destination)})
        env.start()
        self.addCleanup(env.stop)
        db.initialize()

    def test_one_snapshot_per_seoul_date_and_restore_from_wal(self):
        image = b"fictional original"
        with db.database(True) as con:
            con.execute("INSERT INTO users(id, role, login, label) VALUES(1,'admin','office','Office')")
            con.execute("""INSERT INTO docs(id,code,title,status,since,created,updated,file,submitter,nonce)
                        VALUES(1,'TEST-00001','Test','pending',1,1,1,?,1,'test')""", (image,))
            con.execute("INSERT INTO scan_originals VALUES(1,?)", (image,))
            con.execute("INSERT INTO events(doc,rev,step,action,actor,at) VALUES(1,1,1,'submit',1,1)")
            db.record(con, 1, "example", {"test": True})

        # Hold a connection so the latest write stays in the active WAL.
        with closing(sqlite3.connect(self.source)) as keepalive:
            keepalive.execute("PRAGMA wal_autocheckpoint=0")
            keepalive.execute("INSERT INTO versions VALUES(1,1,'sample',1,1,'scan')")
            keepalive.commit()
            first = backups.daily(14 * 3600)  # Jan 1, 23:00 KST
            self.assertIsNone(backups.daily(14 * 3600 + 3599))
            second = backups.daily(15 * 3600)
        self.assertEqual(first.name, "live-1970-01-01.sqlite3")
        self.assertEqual(second.name, "live-1970-01-02.sqlite3")
        self.assertEqual(set(self.destination.iterdir()), {first, second})
        self.assertEqual(first.parent, self.destination)
        with closing(sqlite3.connect(first.resolve().as_uri() + "?mode=ro", uri=True)) as restored:
            for table in ("docs", "events", "versions", "admin_log"):
                self.assertEqual(restored.execute(f"SELECT count(*) FROM {table}").fetchone()[0], 1)
            self.assertEqual(restored.execute("SELECT body FROM scan_originals").fetchone()[0], image)
            self.assertEqual(restored.execute("PRAGMA integrity_check").fetchall(), [("ok",)])
            self.assertEqual(restored.execute("PRAGMA foreign_key_check").fetchall(), [])
        if os.name != "nt":
            self.assertEqual(first.stat().st_mode & 0o077, 0)

    def test_snapshot_sync_uses_a_writable_file_handle(self):
        original_fsync = os.fsync

        def require_writable_handle(descriptor):
            if stat.S_ISREG(os.fstat(descriptor).st_mode):
                os.write(descriptor, b"")
            original_fsync(descriptor)

        with patch.object(backups.os, "fsync", side_effect=require_writable_handle):
            snapshot = backups.daily(0)
        self.assertTrue(snapshot.is_file())

    def test_failed_snapshot_is_retryable_and_never_published(self):
        with patch.object(backups, "_copy_database", side_effect=RuntimeError("copy failed")):
            with self.assertRaisesRegex(RuntimeError, "copy failed"):
                backups.daily(0)
        self.assertEqual(list(self.destination.iterdir()), [])
        self.assertTrue(backups.daily(0).is_file())

    def test_concurrent_workers_publish_one_complete_snapshot(self):
        with ThreadPoolExecutor(max_workers=2) as pool:
            outputs = list(pool.map(backups.daily, [100, 100]))
        self.assertEqual(sum(p is not None for p in outputs), 1)
        self.assertEqual(len(list(self.destination.iterdir())), 1)
