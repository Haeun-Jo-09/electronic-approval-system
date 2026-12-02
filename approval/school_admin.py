"""Administrative workflow changes, with immutable prior decisions."""

import json
from datetime import datetime, timedelta, timezone
from calendar import monthrange

from . import flow, school_roster, subjects
from .db import Issue, database, now, record, rows

WEEK = 7 * 86400
SEOUL = timezone(timedelta(hours=9))
LEVEL = {"subject": 1, "manager": 2, "principal": 3}


def history_start(t):
    date = datetime.fromtimestamp(t, SEOUL)
    year, month = (date.year, date.month - 1) if date.month > 1 else (date.year - 1, 12)
    return int(date.replace(year=year, month=month, day=min(date.day, monthrange(year, month)[1])).timestamp())


def flag(con, doc):
    return dict(con.execute("SELECT * FROM school_status WHERE doc=?", (doc,)).fetchone() or {})


def view_status(doc, meta, t=None):
    t = now() if t is None else t
    if meta.get("withdrawn_at") is not None:
        return "withdrawn"
    approved = meta.get("approved_at")
    if doc["status"] == "approved" and approved is not None and t >= approved + WEEK:
        return "expired"
    return doc["status"]


def cancel(con, doc_id, task_id=None):
    suffix = "" if task_id is None else " AND step=?"
    args = (doc_id,) if task_id is None else (doc_id, task_id)
    con.execute(
        "UPDATE outbox SET state='cancelled',lease=NULL WHERE doc=? "
        "AND state IN ('queued','sending','failed')" + suffix, args
    )
    # A single inbox notice can refer to several parallel reviews. Remove only
    # this assignment from delivery eligibility; another pending task still
    # warrants its shared notification.
    from . import notices
    notices.cancel_pending(con, doc_id, task_id)


def _event(con, user, doc, action, detail, reason):
    t = now()
    event = con.execute(
        "INSERT INTO events(doc,rev,step,action,actor,reason,at) VALUES(?,?,?,?,?,?,?)",
        (doc["id"], doc["rev"], doc["step"], action, user["id"], reason, t),
    ).lastrowid
    record(con, user["id"], action, {"doc": doc["id"], **detail, "reason": reason})
    return event


def review(user, doc_id, data):
    if user["role"] != "admin":
        raise Issue("관리자 권한이 필요합니다.", 403)
    op, scope, target = data.get("op"), data.get("scope"), data.get("target")
    if op not in ("reset", "force_reject", "withdraw") or data.get("confirmed") is not True:
        raise Issue("처리 범위를 확인해 주세요.")
    reason = data.get("reason", "")
    if not isinstance(reason, str) or len(reason) > 2000:
        raise Issue("사유는 2000자 이내로 작성해 주세요.")
    reason = reason.strip()
    with database(True) as con:
        d = flow.get(con, doc_id)
        flow.check_stamp(d, data)
        if not flow.is_school(con, doc_id):
            raise Issue("과목별로 등록된 기안서를 선택해 주세요.", 409)
        old = flag(con, doc_id)
        if view_status(d, old) in ("expired", "withdrawn"):
            raise Issue("기한 만료 또는 회수된 기안서입니다.", 409)
        con.execute("INSERT OR IGNORE INTO school_status(doc) VALUES(?)", (doc_id,))
        t = now()
        if op == "withdraw":
            _event(con, user, d, op, {}, reason)
            con.execute("UPDATE school_status SET withdrawn_at=?,approved_at=NULL,reapproval=0 WHERE doc=?", (t, doc_id))
            con.execute("UPDATE docs SET status='rejected',stamp=stamp+1,updated=? WHERE id=?", (t, doc_id))
            cancel(con, doc_id)
            return
        tasks = rows(con, "SELECT * FROM approval_tasks WHERE doc=? ORDER BY id", (doc_id,))
        lines = rows(con, "SELECT * FROM approval_lines WHERE doc=? ORDER BY id", (doc_id,))
        if op == "force_reject":
            if scope not in ("all", "subject", "line"):
                raise Issue("거절 범위를 선택해 주세요.")
            if ((scope == "line" and type(target) is not int) or
                    (scope == "subject" and not isinstance(target, str))):
                raise Issue("거절할 과목 또는 활동을 선택해 주세요.")
            chosen = [line for line in lines if scope == "all" or
                      (scope == "subject" and line["subject"] == target) or
                      (scope == "line" and line["id"] == target)]
            prior = subjects.committed_marks(con, doc_id)
            chosen = [line for line in chosen if not subjects.line_cancelled(line, prior)]
            if not chosen:
                raise Issue("거절할 활동이 없습니다.", 409)
            marks = [subjects._whole_line(line) for line in chosen]
            event = _event(con, user, d, op, {"scope": scope, "target": target}, reason)
            con.execute("INSERT INTO administrative_marks VALUES(?,?,?)", (event, doc_id, json.dumps(marks)))
            merged = prior + marks
            if all(subjects.line_cancelled(line, merged) for line in lines):
                con.execute("UPDATE docs SET status='rejected',stamp=stamp+1,updated=? WHERE id=?", (t, doc_id))
                con.execute("UPDATE school_status SET approved_at=NULL,forced=1,reapproval=0 WHERE doc=?", (doc_id,))
                cancel(con, doc_id)
                return
            line_ids = {line["id"] for line in chosen}
            changed_subjects = {line["subject"] for line in chosen}
            finished_subject = False
            for task in tasks:
                if task["state"] != "pending":
                    continue
                if task["kind"] == "subject" and task["subject"] not in changed_subjects:
                    continue
                if task["kind"] == "subject" and all(
                    subjects.line_cancelled(line, merged) for line in lines if line["subject"] == task["subject"]
                ):
                    ev = _event(con, user, d, "force_reject", {"task": task["id"]}, reason)
                    con.execute("""UPDATE approval_tasks SET state='rejected',marks='[]',reason=?,
                        version=version+1,finished=?,event_id=? WHERE id=?""", (reason, t, ev, task["id"]))
                    cancel(con, doc_id, task["id"])
                    finished_subject = True
                else:
                    draft = [mark for mark in json.loads(task["marks"]) if mark["line"] not in line_ids]
                    con.execute("UPDATE approval_tasks SET version=version+1,marks=? WHERE id=?",
                                (json.dumps(draft), task["id"]))
            if finished_subject:
                subjects._advance(con, d, {"kind": "subject"}, "", t)
            else:
                con.execute("UPDATE docs SET stamp=stamp+1,updated=? WHERE id=?", (t, doc_id))
            return

        if old.get("forced"):
            raise Issue("전체 강제 거절된 기안서는 새 기안서로 신청해 주세요.", 409)
        if scope == "all":
            stage, selected = 1, None
        elif scope == "stage" and type(target) is int and target in (1, 2, 3):
            stage, selected = target, None
        elif scope == "task" and type(target) is int:
            chosen = next((task for task in tasks if task["id"] == target), None)
            if not chosen or chosen["finished"] is None:
                raise Issue("완료된 결재를 선택해 주세요.")
            stage, selected = LEVEL[chosen["kind"]], target
        else:
            raise Issue("재결재 범위를 선택해 주세요.")
        if stage > d["step"] or not any(task["finished"] is not None and
               LEVEL[task["kind"]] == stage and (selected is None or task["id"] == selected) for task in tasks):
            raise Issue("결재가 완료된 단계 또는 결재 항목을 선택해 주세요.", 409)
        marks = [mark for row in con.execute("SELECT marks FROM administrative_marks WHERE doc=?", (doc_id,))
                 for mark in json.loads(row[0])]
        if stage == 1 and selected:
            name = chosen["subject"]
            if all(subjects.line_cancelled(line, marks) for line in lines if line["subject"] == name):
                raise Issue("관리자가 강제 거절한 과목은 재결재할 수 없습니다.", 409)
        config = school_roster.read(con) if con.execute("SELECT 1 FROM school_directory").fetchone() else {}
        owner = con.execute("SELECT login FROM users WHERE id=?", (d["owner"],)).fetchone()
        classroom = old.get("classroom") or config.get("students", {}).get(owner["login"] if owner else None)
        teachers = config.get("classes", {}).get(classroom, {})
        _event(con, user, d, op, {"scope": scope, "target": target, "stage": stage}, reason)
        for task in tasks:
            level = LEVEL[task["kind"]]
            if level < stage or (level == stage and selected is not None and task["id"] != selected):
                continue
            if level == stage == 1 and all(subjects.line_cancelled(line, marks) for line in lines
                                            if line["subject"] == task["subject"]):
                continue
            if task["kind"] == "subject":
                uid = teachers.get(task["subject"], task["uid"])
            else:
                uid = config.get(task["kind"], task["uid"])
            if not con.execute("SELECT 1 FROM users WHERE id=? AND role='staff' AND active=1", (uid,)).fetchone():
                raise Issue("현재 결재할 수 있는 선생님을 배정한 뒤 재결재를 요청해 주세요.", 409)
            if task["event_id"] is not None:
                con.execute("""INSERT INTO decision_archive(event_id,task,marks,reason,state,started)
                    VALUES(?,?,?,?,?,?)""", (task["event_id"], task["id"], task["marks"], task["reason"],
                                             task["state"], task["started"]))
            con.execute("""UPDATE approval_tasks SET uid=?,state=?,version=version+1,started=?,finished=NULL,
                marks='[]',reason='',event_id=NULL,notified=NULL WHERE id=?""",
                (uid, "pending" if level == stage else "blocked", t if level == stage else None, task["id"]))
            cancel(con, doc_id, task["id"])
            if level == stage:
                renewed = dict(task, uid=uid, version=task["version"] + 1)
                subjects.notify(con, renewed, "assigned_reset_" + str(renewed["version"]))
        con.execute("UPDATE docs SET status='pending',step=?,stamp=stamp+1,since=?,updated=? WHERE id=?", (stage,t,t,doc_id))
        con.execute("UPDATE school_status SET approved_at=NULL,reapproval=1 WHERE doc=?", (doc_id,))
