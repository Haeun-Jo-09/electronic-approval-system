import hashlib
import json
import os
import secrets
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path


class Issue(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status

    def __reduce__(self):
        return (type(self), (str(self), self.status))


def now():
    return int(time.time())


def path():
    return Path(os.getenv("DICS_DB", "data/approval.sqlite3"))


@contextmanager
def database(write=False):
    con = sqlite3.connect(path(), timeout=10, isolation_level=None)
    con.row_factory = sqlite3.Row
    try:
        con.execute("PRAGMA foreign_keys=ON")
        con.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        yield con
        con.commit()
    except BaseException:
        con.rollback()
        raise
    finally:
        con.close()


def _schema(con, name):
    for statement in Path(__file__).with_name(name).read_text().split(";"):
        if statement.strip():
            con.execute(statement)


def initialize():
    path().parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = os.open(path(), os.O_CREAT | os.O_RDWR, 0o600)
    os.close(fd)
    con = sqlite3.connect(path(), isolation_level=None)
    try:
        con.execute("PRAGMA journal_mode=WAL")
        con.execute("BEGIN IMMEDIATE")
        version = con.execute("PRAGMA user_version").fetchone()[0]
        if version > 3:
            raise RuntimeError("지원하는 버전보다 최신 DB입니다.")
        if version == 0:
            _schema(con, "schema.sql")
            for table in ("events", "versions", "admin_log"):
                for verb in ("UPDATE", "DELETE"):
                    con.execute(
                        f"CREATE TRIGGER immutable_{table}_{verb} BEFORE {verb} ON {table} BEGIN SELECT RAISE(ABORT,'append-only'); END"
                    )
        if version < 2:
            _schema(con, "subject_schema.sql")
            con.execute("""CREATE TRIGGER lock_final_task BEFORE UPDATE ON approval_tasks
                        WHEN OLD.finished IS NOT NULL
                        BEGIN SELECT RAISE(ABORT,'finalized task'); END""")
            con.execute("PRAGMA user_version=2")
        if version < 3:
            _schema(con, "operations_schema.sql")
            # Staff reauthenticate with their registered Gmail when moving from Core to Google.
            con.execute("DELETE FROM sessions WHERE uid IN (SELECT id FROM users WHERE role IN ('staff','admin'))")
            con.execute("UPDATE users SET auth_subject=NULL WHERE role IN ('staff','admin') AND auth_subject NOT LIKE 'google:%'")
            con.execute("UPDATE users SET label='관리자' WHERE role='admin' AND lower(label)=lower(email)")
            con.execute("DROP TRIGGER lock_final_task")
            con.execute("""CREATE TRIGGER lock_final_task BEFORE UPDATE ON approval_tasks
                WHEN OLD.finished IS NOT NULL AND NOT (
                    NEW.finished IS NULL AND NEW.version > OLD.version AND
                    EXISTS(SELECT 1 FROM decision_archive WHERE event_id=OLD.event_id AND task=OLD.id)
                ) BEGIN SELECT RAISE(ABORT,'finalized task'); END""")
            for table in ("decision_archive", "administrative_marks", "scan_originals"):
                for verb in ("UPDATE", "DELETE"):
                    con.execute(
                        f"CREATE TRIGGER immutable_{table}_{verb} BEFORE {verb} ON {table} BEGIN SELECT RAISE(ABORT,'append-only'); END"
                    )
            con.execute("PRAGMA user_version=3")
        mode = "demo" if os.getenv("DICS_DEMO") == "1" else "school"
        con.execute("CREATE TABLE IF NOT EXISTS installation (mode TEXT PRIMARY KEY)")
        saved = con.execute("SELECT mode FROM installation").fetchone()
        if saved and saved[0] != mode:
            raise RuntimeError("운영 DB와 데모 DB는 별도 경로를 사용하세요.")
        if not saved:
            con.execute("INSERT INTO installation VALUES(?)", (mode,))
        from . import school_roster
        school_roster.initialize(con)
        con.commit()
    finally:
        con.close()


def rows(con, sql, args=()):
    return [dict(r) for r in con.execute(sql, args)]


def required(value, label, limit=200):
    if not isinstance(value, str) or not (0 < len(value.strip()) <= limit):
        raise Issue(f"{label}을(를) 확인해 주세요. 최대 {limit}자입니다.")
    return value.strip()


def record(con, uid, action, data):
    con.execute(
        "INSERT INTO admin_log(actor,action,detail,at) VALUES(?,?,?,?)",
        (uid, action, json.dumps(data, ensure_ascii=False), now()),
    )


def hashed(secret):
    salt = secrets.token_bytes(16)
    key = hashlib.scrypt(secret.encode(), salt=salt, n=16384, r=8, p=1)
    return salt.hex() + "." + key.hex()


def check_secret(secret, stored):
    salt, key = stored.split(".")
    actual = hashlib.scrypt(
        secret.encode(), salt=bytes.fromhex(salt), n=16384, r=8, p=1
    )
    return secrets.compare_digest(actual.hex(), key)
