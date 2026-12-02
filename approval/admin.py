import json
import os
import re

from . import flow, identity
from .db import Issue, database, hashed, now, record, required, rows


def personal_gmail(address):
    return bool(re.fullmatch(r"[a-z0-9.]+@gmail[.]com", address))


def ensure(user):
    if user["role"] != "admin":
        raise Issue("관리자 권한이 필요합니다.", 403)


def staff(con, uid):
    if not con.execute(
        "SELECT 1 FROM users WHERE role='staff' AND active=1 AND id=?", (uid,)
    ).fetchone():
        raise Issue("승인자를 확인해 주세요.")


def add_staff(user, data):
    ensure(user)
    login = required(data.get("login") or data.get("email"), "교직원 ID", 254)
    label = required(data.get("label"), "승인자 이름", 80)
    email = required(data.get("email"), "알림 이메일", 254)
    if not re.fullmatch(r"[^\s<>@,;]+@[^\s<>@,;]+\.[^\s<>@,;]+", email):
        raise Issue("이메일 주소를 확인해 주세요.")
    encoded = None
    if identity.demo():
        password = required(data.get("password"), "테스트 비밀번호", 256)
        if len(password) < 12:
            raise Issue("교직원 테스트 비밀번호는 12자 이상이어야 합니다.")
        encoded = hashed(password)
    else:
        email = login = email.lower()
        if not personal_gmail(login):
            raise Issue("교직원의 개인 Gmail 주소를 입력해 주세요.")
    with database(True) as con:
        if con.execute(
            "SELECT 1 FROM users WHERE role='staff' AND login=?", (login,)
        ).fetchone():
            raise Issue("이미 등록된 승인자 ID입니다.", 409)
        uid = con.execute(
            "INSERT INTO users(role,login,label,email,password) VALUES('staff',?,?,?,?)",
            (login, label, email, encoded),
        ).lastrowid
        record(con, user["id"], "staff_create", {"id": uid})


def change_staff(user, data):
    ensure(user)
    uid = data.get("uid")
    label = required(data.get("label"), "승인자 이름", 80)
    email = required(data.get("email"), "개인 Gmail", 254).lower()
    active = data.get("active")
    if type(uid) is not int or type(active) is not bool or (not identity.demo() and not personal_gmail(email)):
        raise Issue("교직원 계정 정보를 확인해 주세요.")
    with database(True) as con:
        old = con.execute("SELECT * FROM users WHERE id=? AND role='staff'", (uid,)).fetchone()
        if not old:
            raise Issue("승인자를 확인해 주세요.", 404)
        login = old["login"] if identity.demo() else email
        if con.execute("SELECT 1 FROM users WHERE role='staff' AND login=? AND id<>?", (login,uid)).fetchone():
            raise Issue("이미 등록된 승인자 ID입니다.", 409)
        if not active:
            directory = con.execute("SELECT config FROM school_directory WHERE id=1").fetchone()
            if directory:
                cfg = json.loads(directory[0])
                assigned = {cfg["manager"], cfg["principal"], *(v for c in cfg["classes"].values() for v in c.values())}
                if uid in assigned:
                    raise Issue("담당 배정을 다른 활성 선생님에게 먼저 변경해 주세요.", 409)
            if con.execute("SELECT 1 FROM approval_tasks t JOIN docs d ON d.id=t.doc WHERE t.uid=? AND d.status='pending' AND t.state IN ('pending','blocked')", (uid,)).fetchone():
                raise Issue("진행 중인 결재 담당자를 먼저 변경해 주세요.", 409)
        changed = email != old["email"]
        con.execute("""UPDATE users SET login=?,label=?,email=?,active=?,
           auth_subject=CASE WHEN ? THEN NULL ELSE auth_subject END WHERE id=?""",
           (login,label,email,active,changed,uid))
        if changed or not active:
            con.execute("DELETE FROM sessions WHERE uid=?", (uid,))
            con.execute("DELETE FROM push_subscriptions WHERE uid=?", (uid,))
        record(con, user["id"], "staff_update", {"id": uid, "active": active, "email_changed": changed})


def save_route(user, data):
    ensure(user)
    name = required(data.get("name"), "결재선 이름", 100)
    keywords = data.get("keywords")
    steps = data.get("steps")
    if not isinstance(keywords, list) or not 1 <= len(keywords) <= 20:
        raise Issue("양식명 인식어를 1~20개 입력해 주세요.")
    keywords = [required(k, "양식명 인식어", 100) for k in keywords]
    if any(len(flow.norm(k)) < 2 for k in keywords):
        raise Issue("인식어는 두 글자 이상 입력해 주세요.")
    if (
        not isinstance(steps, list)
        or not 1 <= len(steps) <= 15
        or any(type(s) != int for s in steps)
    ):
        raise Issue("승인 단계를 1~15개 지정해 주세요.")
    with database(True) as con:
        for uid in steps:
            staff(con, uid)
        key = data.get("id")
        if key:
            if not con.execute("SELECT 1 FROM routes WHERE id=?", (key,)).fetchone():
                raise Issue("결재선이 존재하지 않습니다.", 404)
            if con.execute(
                "SELECT 1 FROM routes WHERE id<>? AND name=?", (key, name)
            ).fetchone():
                raise Issue("이미 사용 중인 결재선 이름입니다.")
            con.execute(
                "UPDATE routes SET name=?,keywords=?,active=? WHERE id=?",
                (
                    name,
                    json.dumps(keywords, ensure_ascii=False),
                    int(data.get("active", True) is True),
                    key,
                ),
            )
            con.execute("DELETE FROM route_steps WHERE route=?", (key,))
        else:
            if con.execute("SELECT 1 FROM routes WHERE name=?", (name,)).fetchone():
                raise Issue("이미 사용 중인 결재선 이름입니다.")
            key = con.execute(
                "INSERT INTO routes(name,keywords,active) VALUES(?,?,?)",
                (
                    name,
                    json.dumps(keywords, ensure_ascii=False),
                    int(data.get("active", True) is True),
                ),
            ).lastrowid
        con.executemany(
            "INSERT INTO route_steps VALUES(?,?,?)",
            [(key, i, uid) for i, uid in enumerate(steps, 1)],
        )
        record(con, user["id"], "route_save", {"id": key, "steps": steps, "name": name})


def grant(user, data):
    ensure(user)
    if os.getenv("DICS_DELEGATION") != "1":
        raise Issue("대리 승인 기능은 학교 설정에서 꺼져 있습니다.", 403)
    with database(True) as con:
        t = now()
        if "revoke" in data:
            changed = con.execute(
                "UPDATE delegates SET revoked=? WHERE id=? AND revoked IS NULL",
                (t, data["revoke"]),
            ).rowcount
            if not changed:
                raise Issue("유효한 지정이 없습니다.")
            record(con, user["id"], "delegation_revoke", {"id": data["revoke"]})
            return
        p, d = data.get("principal"), data.get("deputy")
        staff(con, p)
        staff(con, d)
        start, end = data.get("starts"), data.get("ends")
        if (
            p == d
            or type(start) != int
            or type(end) != int
            or not start < end
            or end <= t
        ):
            raise Issue("서로 다른 담당자와 유효한 기간을 선택해 주세요.")
        if con.execute(
            "SELECT 1 FROM delegates WHERE principal=? AND starts<? AND ends>? AND revoked IS NULL",
            (p, end, start),
        ).fetchone():
            raise Issue("지정 기간이 겹칩니다.")
        ref = required(data.get("authority"), "학교 지정 근거", 200)
        reason = required(data.get("reason"), "장기 부재 사유", 500)
        key = con.execute(
            "INSERT INTO delegates(principal,deputy,starts,ends,reason,authority,creator) VALUES(?,?,?,?,?,?,?)",
            (p, d, start, end, reason, ref, user["id"]),
        ).lastrowid
        record(con, user["id"], "delegation_grant", {"id": key})


def overview(user):
    ensure(user)
    with database() as con:
        routes = rows(con, "SELECT * FROM routes ORDER BY id")
        for r in routes:
            r["keywords"] = json.loads(r["keywords"])
            r["steps"] = [
                x[0]
                for x in con.execute(
                    "SELECT uid FROM route_steps WHERE route=? ORDER BY seq", (r["id"],)
                )
            ]
        return {
            "demo": identity.demo(),
            "staff": rows(
                con,
                "SELECT id,login,label,email,active FROM users WHERE role='staff' ORDER BY id",
            ),
            "routes": routes,
            "school": (lambda row: json.loads(row[0]) if row else None)(con.execute("SELECT config FROM school_directory WHERE id=1").fetchone()),
            "scan_queue": rows(con, "SELECT id,title,reason,created FROM school_scan_queue WHERE status='waiting' ORDER BY id LIMIT 100"),
            "delegation": os.getenv("DICS_DELEGATION") == "1",
            "grants": rows(
                con,
                "SELECT g.*,p.label principal_name,d.label deputy_name FROM delegates g JOIN users p ON p.id=g.principal JOIN users d ON d.id=g.deputy ORDER BY g.id DESC LIMIT 100",
            ),
            "deliveries": rows(
                con,
                "SELECT o.id,d.code,u.label,o.kind,o.state,o.attempts,o.error FROM outbox o JOIN docs d ON d.id=o.doc JOIN users u ON u.id=o.uid ORDER BY o.id DESC LIMIT 100",
            ),
            "overdue": con.execute(
                "SELECT count(*) FROM docs WHERE status='pending' AND since<=?",
                (now() - 7200,),
            ).fetchone()[0],
        }
