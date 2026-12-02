import json
import os
import re
import secrets
import unicodedata

from . import identity
from .db import Issue, database, now, record, required, rows
from .scans import fingerprint

CURRENT = "SELECT uid FROM steps WHERE doc=? AND seq=?"


def norm(s):
    return re.sub(r"[\W_]+", "", unicodedata.normalize("NFKC", s).casefold())


def route_matches(con, filename, text):
    # Use the heading, not references to other forms in the body.
    heads = [norm(filename)] + [norm(x) for x in text.splitlines()[:6] if x.strip()]
    return [
        r["id"]
        for r in con.execute("SELECT * FROM routes WHERE active=1")
        if any(norm(k) in head for k in json.loads(r["keywords"]) for head in heads)
    ]


def log(con, doc, action, actor, reason="", principal=None, delegation=None):
    con.execute(
        "INSERT INTO events(doc,rev,step,action,actor,principal,delegation,reason,at) VALUES(?,?,?,?,?,?,?,?,?)",
        (
            doc["id"],
            doc["rev"],
            doc["step"],
            action,
            actor,
            principal,
            delegation,
            reason,
            now(),
        ),
    )


def get(con, doc_id):
    row = con.execute(
        "SELECT id,code,owner,title,status,rev,stamp,step,since,created,updated,route_name,review,hinted_login FROM docs WHERE id=?",
        (doc_id,),
    ).fetchone()
    if not row:
        raise Issue("문서를 찾을 수 없습니다.", 404)
    return dict(row)


def delegation(con, uid, deputy, t):
    if os.getenv("DICS_DELEGATION") != "1":
        return None
    return con.execute(
        "SELECT id FROM delegates WHERE principal=? AND deputy=? AND starts<=? AND ends>? AND revoked IS NULL",
        (uid, deputy, t, t),
    ).fetchone()


def is_school(con, doc_id):
    return bool(con.execute(
        "SELECT 1 FROM approval_tasks WHERE doc=? LIMIT 1", (doc_id,)
    ).fetchone())


def legacy_only(con, doc_id):
    if is_school(con, doc_id):
        raise Issue("과목별 결재 화면에서 처리해 주세요.", 403)


def actor_for(con, doc, user):
    if doc["status"] != "pending" or user["role"] != "staff":
        return None
    uid = con.execute(CURRENT, (doc["id"], doc["step"])).fetchone()[0]
    if uid == user["id"]:
        return (uid, None)
    grant = delegation(con, uid, user["id"], now())
    return (uid, grant[0]) if grant else None


def access(con, doc, user):
    if (
        user["role"] == "admin"
        or doc["owner"] == user["id"]
        or actor_for(con, doc, user)
    ):
        return
    if (
        user["role"] == "staff"
        and doc["status"] == "approved"
        and con.execute(
            "SELECT 1 FROM events WHERE doc=? AND action='approve' AND actor=?",
            (doc["id"], user["id"]),
        ).fetchone()
    ):
        return
    raise Issue("문서를 찾을 수 없습니다.", 404)


def check_stamp(doc, data):
    if doc["stamp"] != data.get("stamp"):
        raise Issue("다른 사람이 먼저 처리했습니다. 새로고침 후 확인해 주세요.", 409)


def queue(con, doc_id, kind, uid=None):
    d = get(con, doc_id)
    principal = con.execute(CURRENT, (doc_id, d["step"])).fetchone()[0]
    uid = uid or principal
    con.execute(
        "INSERT OR IGNORE INTO outbox(doc,rev,step,uid,kind,due) VALUES(?,?,?,?,?,?)",
        (doc_id, d["rev"], d["step"], uid, kind, now()),
    )


def assign(con, doc_id, route, owner, actor):
    r = con.execute(
        "SELECT name FROM routes WHERE id=? AND active=1", (route,)
    ).fetchone()
    if (
        not r
        or not con.execute(
            "SELECT 1 FROM route_steps WHERE route=?", (route,)
        ).fetchone()
    ):
        raise Issue("사용할 수 있는 결재선을 선택해 주세요.")
    t = now()
    con.execute(
        "INSERT INTO steps SELECT ?,seq,uid FROM route_steps WHERE route=?",
        (doc_id, route),
    )
    con.execute(
        """UPDATE docs SET core_student_id=(SELECT core_student_id FROM users WHERE id=?),owner=?,status='pending',step=1,stamp=stamp+1,since=?,updated=?,
        route_name=?,review='',hinted_login='' WHERE id=?""",
        (owner, owner, t, t, r[0], doc_id),
    )
    log(con, get(con, doc_id), "routed", actor, r[0])
    queue(con, doc_id, "assigned")


def submit(user, nonce, scan_result):
    body, name, extracted, numbers = scan_result
    required(nonce, "접수 식별값", 100)
    student = user["role"] == "student"
    if not student and user["role"] != "admin":
        raise Issue("접수 권한이 없습니다.", 403)
    known = False
    if not student and len(numbers) == 1:
        try:
            known = identity.lookup(numbers[0])
        except Issue:
            pass
    scan_hash = fingerprint(body)
    with database(True) as con:
        existing = con.execute(
            """SELECT d.id,d.title,v.sha256 FROM docs d
            JOIN versions v ON v.doc=d.id AND v.rev=1
            WHERE d.submitter=? AND d.nonce=?""",
            (user["id"], nonce),
        ).fetchone()
        if existing:
            if existing["title"] != name or existing["sha256"] != scan_hash:
                raise Issue(
                    "다른 파일에 사용된 접수 식별값입니다. 파일을 다시 선택해 주세요.", 409
                )
            return get(con, existing["id"])
        labels = [
            norm(s)
            for s in re.findall(
                r"(?:성명|이름|student name)[ \t]*[:：][ \t]*([^\n\r]{1,80})",
                extracted,
                re.I,
            )
        ]
        if student:
            owner = user["id"]
            match = numbers == [user["login"]] and (
                not labels or set(labels) == {norm(user["label"])}
            )
        else:
            match = bool(known and labels and set(labels) == {norm(known[1])})
            owner = identity.remember(con, numbers[0], *known[:2]) if match else None
        candidates = route_matches(con, name, extracted)
        issues = []
        if not match:
            issues.append("스캔 학번·성명 확인 필요")
        if len(candidates) != 1:
            issues.append("결재 양식 확인 필요")
        code = secrets.token_hex(5).upper()
        code = code[:5] + "-" + code[5:]
        t = now()
        doc_id = con.execute(
            """INSERT INTO docs(code,owner,title,status,since,created,updated,review,hinted_login,file,submitter,nonce)
            VALUES(?,?,?,'submitted',?,?,?,?,?,?,?,?)""",
            (
                code,
                owner,
                name,
                t,
                t,
                t,
                " · ".join(issues),
                ", ".join(numbers)[:100],
                body,
                user["id"],
                nonce,
            ),
        ).lastrowid
        con.execute(
            "UPDATE docs SET core_student_id=(SELECT core_student_id FROM users WHERE id=?) WHERE id=?",
            (owner, doc_id),
        )
        con.execute(
            "INSERT INTO versions VALUES(?,?,?,?,?,?)",
            (doc_id, 1, scan_hash, user["id"], t, "scan"),
        )
        log(con, get(con, doc_id), "submit", user["id"])
        if not issues:
            assign(con, doc_id, candidates[0], owner, user["id"])
        return get(con, doc_id)


def awaiting_classification(con, doc_id, data):
    legacy_only(con, doc_id)
    d = get(con, doc_id)
    check_stamp(d, data)
    if d["status"] != "submitted":
        raise Issue("이미 분류된 문서입니다.", 409)
    return d


def manual(user, doc_id, data):
    if user["role"] != "admin":
        raise Issue("관리자 권한이 필요합니다.", 403)
    number = identity.student_number(data.get("student"))
    with database(True) as con:
        awaiting_classification(con, doc_id, data)
        filer = con.execute(
            """SELECT u.id,u.login FROM docs d JOIN users u ON u.id=d.submitter
            WHERE d.id=? AND d.owner=u.id AND d.core_student_id=u.core_student_id
            AND u.role='student'""",
            (doc_id,),
        ).fetchone()
        if filer:
            if number != filer["login"]:
                raise Issue("본인 인증으로 접수한 학생의 학번을 확인해 주세요.")
            assign(con, doc_id, data.get("route"), filer["id"], user["id"])
            return

    profile = identity.lookup(number)
    if not profile:
        raise Issue("DICS-Core에서 확인된 학번을 입력해 주세요.")
    with database(True) as con:
        d = awaiting_classification(con, doc_id, data)
        owner = identity.remember(con, number, *profile[:2])
        if d["owner"] and d["owner"] != owner:
            raise Issue("기존 학생과 다른 학번입니다. 본인 문서로 다시 접수해 주세요.")
        assign(con, doc_id, data.get("route"), owner, user["id"])


def decide(user, doc_id, data):
    action = data.get("action")
    if action not in ("approve", "revise", "reject"):
        raise Issue("처리 결과를 확인해 주세요.")
    reason = (
        required(data.get("reason"), "처리 사유", 2000) if action != "approve" else ""
    )
    with database(True) as con:
        legacy_only(con, doc_id)
        d = get(con, doc_id)
        access(con, d, user)
        check_stamp(d, data)
        who = actor_for(con, d, user)
        if not who:
            raise Issue("현재 단계의 승인 권한이 필요합니다.", 403)
        log(con, d, action, user["id"], reason, *who)
        step = d["step"]
        advancing = action == "approve" and bool(
            con.execute(CURRENT, (doc_id, step + 1)).fetchone()
        )
        status = (
            "pending"
            if advancing
            else {"approve": "approved", "revise": "revision", "reject": "rejected"}[
                action
            ]
        )
        con.execute(
            "UPDATE docs SET status=?,step=?,stamp=stamp+1,since=?,updated=? WHERE id=?",
            (status, step + int(advancing), now(), now(), doc_id),
        )
        con.execute(
            "UPDATE outbox SET state='cancelled' WHERE doc=? AND state IN ('queued','sending','failed')",
            (doc_id,),
        )
        if advancing:
            queue(con, doc_id, "assigned")


def revised(user, doc_id, data, body, method):
    with database(True) as con:
        legacy_only(con, doc_id)
        d = get(con, doc_id)
        access(con, d, user)
        check_stamp(d, data)
        if (
            user["role"] != "student"
            or d["owner"] != user["id"]
            or d["status"] not in ("revision", "rejected")
        ):
            raise Issue("수정 요청 또는 반려된 본인 문서만 재제출할 수 있습니다.", 403)
        if con.execute(
            "SELECT sha256 FROM versions WHERE doc=? AND rev=?", (doc_id, d["rev"])
        ).fetchone()[0] == fingerprint(body):
            raise Issue("변경한 문서를 선택해 주세요.")
        t = now()
        con.execute(
            """UPDATE docs SET file=?,rev=rev+1,stamp=stamp+1,step=1,status='pending',since=?,updated=? WHERE id=?""",
            (body, t, t, doc_id),
        )
        con.execute(
            "INSERT INTO versions VALUES(?,?,?,?,?,?)",
            (doc_id, d["rev"] + 1, fingerprint(body), user["id"], t, method),
        )
        log(con, get(con, doc_id), "resubmit", user["id"])
        queue(con, doc_id, "assigned")
