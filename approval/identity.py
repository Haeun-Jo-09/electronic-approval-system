import hashlib
from . import core
import os
import re
import secrets

from .db import Issue, check_secret, database, hashed, now, record, required

DUMMY_HASH = hashed(secrets.token_urlsafe(28))


def student_number(value):
    value = required(value, "학번", 24)
    if not re.fullmatch(r"[0-9]{4}", value):
        raise Issue("학번 형식을 확인해 주세요.")
    return value


def demo():
    return os.getenv("DICS_DEMO") == "1"


def remember(con, number, core_id, label=None):
    if not core_id:
        raise Issue("CORE 식별자가 필요합니다.")
    con.execute(
        """INSERT INTO users(role,login,label,core_student_id) VALUES('student',?,?,?)
        ON CONFLICT(core_student_id) DO UPDATE SET login=excluded.login,label=excluded.label""",
        (number, label or number, core_id),
    )
    return con.execute(
        "SELECT id FROM users WHERE core_student_id=?", (core_id,)
    ).fetchone()[0]


def lookup(number):
    number = student_number(number)
    if demo():
        with database() as con:
            row = con.execute(
                "SELECT core_student_id,label FROM users WHERE role='student' AND login=?",
                (number,),
            ).fetchone()
            return tuple(row) if row else None
    return core.roster(number)


def rate(ip, role, login):
    with database(True) as con:
        t = now()
        con.execute("DELETE FROM attempts WHERE since<=?", (t - 300,))
        for kind, value, limit in (("network", ip, 80), (role, login, 10)):
            key = hashlib.sha256((kind + "|" + value).encode()).hexdigest()
            con.execute(
                "INSERT INTO attempts VALUES(?,1,?) ON CONFLICT(key) DO UPDATE SET hits=hits+1",
                (key, t),
            )
            if (
                con.execute("SELECT hits FROM attempts WHERE key=?", (key,)).fetchone()[
                    0
                ]
                > limit
            ):
                raise Issue("로그인 시도가 많습니다. 5분 뒤 다시 시도해 주세요.", 429)


def authenticate(role, login, password, ip):
    login = required(login, "계정", 254)
    if role in ("staff", "admin") and not demo():
        login = login.lower()
    password = required(password, "인증 정보", 256)
    if role not in ("student", "staff", "admin"):
        raise Issue("로그인 유형을 확인해 주세요.")
    rate(ip, role, login)
    with database() as con:
        user = con.execute(
            "SELECT * FROM users WHERE login=? AND role=?", (login, role)
        ).fetchone()
    label = None
    core_id = None
    auth_id = None
    if demo():
        valid = check_secret(
            password, (user and user["password"]) or DUMMY_HASH
        ) and bool(user)
        core_id = user["core_student_id"] if valid else None
        label = user["label"] if valid else None
    elif role == "student":
        number = student_number(login)
        if not re.fullmatch(r"[0-9]{6}", password):
            raise Issue("PIN은 6자리 숫자입니다.", 401)
        core_id, label = core.student(number, password)
        valid = True
    else:
        if not user or login.lower().endswith("@sp.dics.kr"):
            raise Issue("교직원 계정과 권한을 확인해 주세요.", 401)
        _, auth_id = core.sign_in(user["email"], password)
        valid = user["auth_subject"] in (None, auth_id)
    if not valid:
        raise Issue("계정 또는 인증 정보가 일치하지 않습니다.", 401)
    token = secrets.token_urlsafe(32)
    with database(True) as con:
        uid = remember(con, login, core_id, label) if role == "student" else user["id"]
        if demo() and role in ("admin", "staff") and not con.execute(
            "SELECT 1 FROM users WHERE id=? AND password=?", (uid, user["password"])
        ).fetchone():
            raise Issue("비밀번호가 변경되었습니다. 다시 로그인해 주세요.", 401)
        if auth_id:
            bound = con.execute(
                "UPDATE users SET auth_subject=? WHERE id=? AND (auth_subject IS NULL OR auth_subject=?)",
                (auth_id, uid, auth_id),
            ).rowcount
            if not bound:
                raise Issue("인증 계정 연결이 변경되었습니다.", 403)
        t = now()
        con.execute(
            "DELETE FROM sessions WHERE expires<=? OR (uid IN (SELECT id FROM users WHERE role='student') AND touched<=?)",
            (t, t - 120),
        )
        con.execute(
            "INSERT INTO sessions VALUES(?,?,?,?)",
            (digest(token), uid, t, t + (900 if role == "student" else 28800)),
        )
    return token


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def session(token, touch=False):
    if not token:
        raise Issue("로그인이 필요합니다.", 401)
    with database(touch) as con:
        entry = con.execute(
            """SELECT u.id,u.login,u.role,u.label,u.core_student_id,s.touched,s.expires FROM sessions s
             JOIN users u ON u.id=s.uid WHERE s.token=?""",
            (digest(token),),
        ).fetchone()
        if (
            not entry
            or entry["expires"] <= now()
            or (entry["role"] == "student" and entry["touched"] + 120 <= now())
        ):
            raise Issue("로그인이 만료되었습니다.", 401)
        if touch:
            con.execute(
                "UPDATE sessions SET touched=? WHERE token=?", (now(), digest(token))
            )
        return dict(entry)


def change_password(user, data):
    if user["role"] not in ("admin", "staff"):
        raise Issue("교직원 계정에서만 변경할 수 있습니다.", 403)
    current = required(data.get("current"), "현재 비밀번호", 256)
    new = required(data.get("new"), "새 비밀번호", 256)
    if len(new) < 12 or new != data.get("confirm") or new != data["new"]:
        raise Issue("새 비밀번호는 앞뒤 공백 없이 12~256자로 입력하고 재입력 값을 확인해 주세요.")
    if current == new:
        raise Issue("기존과 다른 비밀번호를 입력해 주세요.")
    with database(True) as con:
        account = con.execute(
            "SELECT password, email, auth_subject FROM users WHERE id=? AND role=?",
            (user["id"], user["role"]),
        ).fetchone()
        if not account:
            raise Issue("계정을 확인해 주세요.", 403)
        if demo():
            if not check_secret(current, account["password"]):
                raise Issue("현재 비밀번호를 확인해 주세요.", 403)
            con.execute("UPDATE users SET password=? WHERE id=?", (hashed(new), user["id"]))
        else:
            token, subject = core.sign_in(account["email"], current)
            if subject != account["auth_subject"]:
                raise Issue("학교 계정 연결을 확인해 주세요.", 403)
            core.post("/auth/v1/user", {"password": new, "current_password": current}, token, method="PUT")
        con.execute("DELETE FROM sessions WHERE uid=?", (user["id"],))
        record(con, user["id"], "change_password", {})
