"""Per-subject parallel decisions followed by one manager and one principal."""

import json
import math
import secrets

from . import flow
from .db import Issue, database, now, required, rows
from .scans import fingerprint


def notify(con, task, kind="assigned"):
    con.execute(
        """INSERT OR IGNORE INTO outbox(doc,rev,step,uid,kind,due)
           VALUES(?,1,?,?,?,?)""",
        (task["doc"], task["id"], task["uid"], kind, now()),
    )


def create(con, user, nonce, owner_id, body, title, lines, teachers, manager_id, principal_id):
    """Called inside the intake write transaction, with verified identity, form and roster."""
    if user["role"] not in ("student", "admin") or (
        user["role"] == "student" and user["id"] != owner_id
    ):
        raise Issue("접수 권한이 없습니다.", 403)
    nonce = required(nonce, "접수 식별값", 100)
    sha = fingerprint(body)
    prior = con.execute(
        """SELECT d.id,d.owner,d.title,v.sha256 FROM docs d JOIN versions v
           ON v.doc=d.id AND v.rev=1 WHERE d.submitter=? AND d.nonce=?""",
        (user["id"], nonce),
    ).fetchone()
    if prior:
        if (prior["sha256"] != sha or prior["title"] != title or prior["owner"] != owner_id
                or not flow.is_school(con, prior["id"])):
            raise Issue("다른 기안서에 사용된 접수 식별값입니다.", 409)
        return flow.get(con, prior["id"])

    owner = con.execute(
        "SELECT core_student_id FROM users WHERE id=? AND role='student'", (owner_id,)
    ).fetchone()
    if not owner:
        raise Issue("학교 명단에서 학생을 확인해 주세요.")
    subjects = list(dict.fromkeys(line["subject"] for line in lines))
    if not subjects or any(not name or name not in teachers for name in subjects):
        raise Issue("각 줄의 과목 표시와 담당 교사를 확인해 주세요.")
    tasks = [("subject", name, teachers[name]) for name in subjects]
    tasks.extend([("manager", "", manager_id), ("principal", "", principal_id)])
    for uid in {t[2] for t in tasks}:
        if not con.execute("SELECT 1 FROM users WHERE role='staff' AND id=?", (uid,)).fetchone():
            raise Issue("학년·반의 과목 선생님과 담당·교장 선생님 배정을 확인해 주세요.")
    token = secrets.token_hex(5).upper()
    code = token[:5] + "-" + token[5:]
    t = now()
    doc_id = con.execute(
        """INSERT INTO docs(code,owner,core_student_id,title,status,step,since,created,
           updated,route_name,file,submitter,nonce)
           VALUES(?,?,?,?,'pending',1,?,?,?,'과목별 기안서',?,?,?)""",
        (code, owner_id, owner[0], title, t, t, t, body, user["id"], nonce),
    ).lastrowid
    con.execute("INSERT INTO versions VALUES(?,1,?,?,?,'scan')", (doc_id, sha, user["id"], t))
    for line in lines:
        bounds = [line[k] for k in ("x0", "y0", "x1", "y1")]
        ink = line.get("ink") or [[line["x0"], line["x1"]]]
        con.execute(
            "INSERT INTO approval_lines(doc,subject,page,x0,y0,x1,y1,ink) VALUES(?,?,?,?,?,?,?,?)",
            (doc_id, line["subject"], line["page"], *bounds, json.dumps(ink)),
        )
    for kind, name, uid in tasks:
        state = "pending" if kind == "subject" else "blocked"
        con.execute(
            "INSERT INTO approval_tasks(doc,kind,subject,uid,state,started) VALUES(?,?,?,?,?,?)",
            (doc_id, kind, name, uid, state, t if state == "pending" else None),
        )
    for task in con.execute("SELECT * FROM approval_tasks WHERE doc=? AND state='pending'", (doc_id,)):
        notify(con, task)
    doc = flow.get(con, doc_id)
    flow.log(con, doc, "submit", user["id"])
    flow.log(con, doc, "routed", user["id"])
    return doc


def committed_marks(con, doc_id):
    marks = []
    for row in con.execute(
        "SELECT marks FROM approval_tasks WHERE doc=? AND finished IS NOT NULL ORDER BY event_id",
        (doc_id,),
    ):
        marks.extend(json.loads(row[0]))
    for row in con.execute("SELECT marks FROM administrative_marks WHERE doc=? ORDER BY event_id", (doc_id,)):
        marks.extend(json.loads(row[0]))
    return marks


def line_cancelled(line, marks):
    """A line is exhausted when strokes cover every occupied x-span of its handwriting."""
    spans = line["ink"]
    if isinstance(spans, str):
        spans = json.loads(spans)
    strokes = sorted(
        (m["x"], m["end"]) for m in marks if m["line"] == line["id"]
    )
    if not strokes:
        return False
    # Allow two thousandths of a page for pointer/raster rounding. Blank space
    # between distinct words does not need to be crossed out.
    epsilon = 0.002
    for start, end in spans:
        cursor = start
        covered = False
        for left, right in strokes:
            if left > cursor + epsilon:
                break
            if right < cursor - epsilon:
                continue
            cursor = max(cursor, right)
            if cursor >= end - epsilon:
                covered = True
                break
        if not covered:
            return False
    return True


def _validated_marks(marks, editable):
    if not isinstance(marks, list) or len(marks) > 250:
        raise Issue("취소선 수를 확인해 주세요. 한 번의 결재에는 250개까지 표시할 수 있습니다.")
    result = []
    for m in marks:
        if not isinstance(m, dict) or type(m.get("line")) is not int or m["line"] not in editable:
            raise Issue("현재 결재할 수 있는 줄에만 취소선을 표시할 수 있습니다.")
        x, end, y = (m.get(k) for k in ("x", "end", "y"))
        if not all(type(v) in (int, float) and 0 <= v <= 1 and math.isfinite(v) for v in (x, end, y)):
            raise Issue("취소선 좌표를 확인해 주세요.")
        left, right = sorted((x, end))
        line = editable[m["line"]]
        if not (line["x0"] <= left < right <= line["x1"] and line["y0"] <= y <= line["y1"]):
            raise Issue("해당 줄 안에 취소선을 그어 주세요.")
        result.append({"line": line["id"], "x": left, "end": right, "y": y})
    return result


def _whole_line(line):
    return {
        "line": line["id"], "x": line["x0"], "end": line["x1"],
        "y": (line["y0"] + line["y1"]) / 2,
    }


def _advance(con, doc, task, result, t):
    stage, status = doc["step"], "pending"
    next_kind = None
    if task["kind"] == "subject":
        pending = con.execute(
            "SELECT 1 FROM approval_tasks WHERE doc=? AND kind='subject' AND state='pending' LIMIT 1",
            (doc["id"],),
        ).fetchone()
        if not pending:
            marks = committed_marks(con, doc["id"])
            lines = con.execute("SELECT id,ink FROM approval_lines WHERE doc=?", (doc["id"],))
            if any(not line_cancelled(line, marks) for line in lines):
                next_kind, stage = "manager", 2
            else:
                status = "rejected"
    elif result == "rejected" or task["kind"] == "principal":
        status = result
    else:
        next_kind, stage = "principal", 3

    con.execute(
        """UPDATE docs SET status=?,step=?,updated=?,stamp=stamp+1,
           since=CASE WHEN step<>? OR status<>? THEN ? ELSE since END WHERE id=?""",
        (status, stage, t, stage, status, t, doc["id"]),
    )
    if status in ("approved", "rejected"):
        con.execute("""INSERT INTO school_status(doc,approved_at) VALUES(?,?)
            ON CONFLICT(doc) DO UPDATE SET approved_at=excluded.approved_at,reapproval=0""",
            (doc["id"], t if status == "approved" else None))
    if next_kind:
        con.execute(
            """UPDATE approval_tasks SET state='pending',started=?
               WHERE doc=? AND kind=? AND state='blocked'""",
            (t, doc["id"], next_kind),
        )
        next_task = con.execute(
            "SELECT * FROM approval_tasks WHERE doc=? AND kind=?", (doc["id"], next_kind)
        ).fetchone()
        if next_task and next_task["state"] == "pending":
            notify(con, next_task, "assigned" if next_task["version"] == 1 else "assigned_reset_" + str(next_task["version"]))


def act(user, doc_id, data):
    """Save a private draft or finalize exactly one task using its own version."""
    if user["role"] != "staff":
        raise Issue("현재 결재자의 권한이 필요합니다.", 403)
    action = data.get("action")
    if action not in ("save", "complete", "reject") or type(data.get("task")) is not int:
        raise Issue("결재 항목과 처리 방법을 확인해 주세요.")
    with database(True) as con:
        task = con.execute(
            "SELECT * FROM approval_tasks WHERE doc=? AND id=? AND uid=?",
            (doc_id, data["task"], user["id"]),
        ).fetchone()
        if not task:
            raise Issue("본인이 맡은 결재 항목을 선택해 주세요.", 403)
        doc = flow.get(con, doc_id)
        if (task["state"] != "pending" or doc["status"] != "pending"
                or type(data.get("version")) is not int or task["version"] != data["version"]):
            raise Issue("결재 상태가 바뀌었습니다. 새로고침 후 확인해 주세요.", 409)
        reason = data.get("reason", task["reason"])
        if not isinstance(reason, str) or len(reason) > 2000:
            raise Issue("사유는 2000자 이내로 작성해 주세요.")
        reason = reason.strip()
        scope = task["subject"] if task["kind"] == "subject" else "기안서 전체"
        lines = rows(con, "SELECT * FROM approval_lines WHERE doc=?", (doc_id,))
        prior = committed_marks(con, doc_id)
        editable = {
            line["id"]: line for line in lines
            if (task["kind"] != "subject" or line["subject"] == task["subject"])
            and not line_cancelled(line, prior)
        }
        marks = _validated_marks(data.get("marks", json.loads(task["marks"])), editable)
        if action == "reject":
            if data.get("confirmed") is not True:
                return {"confirmation": True, "scope": scope}
            marks = [_whole_line(line) for line in editable.values()]
        elif action == "complete" and all(
            line_cancelled(line, prior + marks) for line in editable.values()
        ):
            return {"confirmation": True, "scope": scope}

        encoded = json.dumps(marks, allow_nan=False, separators=(",", ":"))
        version = task["version"] + 1
        if action == "save":
            con.execute(
                "UPDATE approval_tasks SET marks=?,reason=?,version=? WHERE id=?",
                (encoded, reason, version, task["id"]),
            )
            return {"ok": True, "version": version}

        t = now()
        result = "rejected" if action == "reject" else "approved"
        event_id = con.execute(
            """INSERT INTO events(doc,rev,step,action,actor,principal,reason,at)
               VALUES(?,?,?,?,?,?,?,?)""",
            (doc_id, doc["rev"], doc["step"], "reject" if action == "reject" else "approve",
             user["id"], task["uid"], reason, t),
        ).lastrowid
        con.execute(
            """UPDATE approval_tasks SET state=?,marks=?,reason=?,version=?,finished=?,event_id=?
               WHERE id=?""", (result, encoded, reason, version, t, event_id, task["id"])
        )
        from .school_admin import cancel
        cancel(con, doc_id, task["id"])
        _advance(con, doc, task, result, t)
        return {"ok": True, "version": version}
