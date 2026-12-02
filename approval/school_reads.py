"""Read projections for school approvals. Draft marks are visible only to their author."""

import json
from collections import defaultdict

import pymupdf as pdf

from . import subjects
from .db import Issue, rows


STAGES = {1: "subjects", 2: "manager", 3: "principal"}
LEVEL = {"subject": 1, "manager": 2, "principal": 3}


def stage(doc):
    return STAGES[doc["step"]] if doc["status"] == "pending" else "done"


def access(con, doc, user):
    if user["role"] == "admin" or doc["owner"] == user["id"]:
        return
    if user["role"] == "staff" and con.execute(
        """SELECT 1 FROM approval_tasks WHERE doc=? AND uid=?
           AND state IN ('pending','approved','rejected')""",
        (doc["id"], user["id"]),
    ).fetchone():
        return
    raise Issue("문서를 찾을 수 없습니다.", 404)


def subject_results(doc_status, tasks, lines, marks):
    by_subject = defaultdict(list)
    for line in lines:
        by_subject[line["subject"]].append(line)
    by_line = defaultdict(list)
    for mark in marks:
        by_line[mark["line"]].append(mark)
    result = []
    for task in tasks:
        if task["kind"] != "subject":
            continue
        name = task["subject"]
        state = task["state"]
        if state == "approved" and task["marks"]:
            state = "partial"
        subject_lines = by_subject[name]
        has_marks = any(by_line[line["id"]] for line in subject_lines)
        cancelled = has_marks and all(
            subjects.line_cancelled(line, by_line[line["id"]]) for line in subject_lines
        )
        if doc_status in ("rejected", "expired", "withdrawn") or state == "rejected" or cancelled:
            use = "denied"
        elif doc_status == "approved":
            use = "partial" if has_marks else "allowed"
        else:
            use = "pending"
        result.append({"name": name, "state": state, "use": use})
    return result


def committed_projections(con, doc_ids):
    if not doc_ids:
        return {}
    placeholders = ",".join("?" for _ in doc_ids)
    # Restrict the projection at the database: pending marks never enter the
    # board or scan, including marks saved by another parallel reviewer.
    tasks = rows(
        con,
        f"""SELECT doc,kind,subject,state,
                   CASE WHEN state IN ('approved','rejected') THEN marks ELSE '[]' END AS marks
            FROM approval_tasks WHERE doc IN ({placeholders}) ORDER BY id""",
        doc_ids,
    )
    if not tasks:
        return {}
    task_groups = defaultdict(list)
    line_groups = defaultdict(list)
    mark_groups = defaultdict(list)
    for task in tasks:
        doc_id = task["doc"]
        task["marks"] = json.loads(task["marks"])
        task_groups[doc_id].append(task)
        mark_groups[doc_id].extend(task["marks"])
    for line in rows(
        con, f"SELECT * FROM approval_lines WHERE doc IN ({placeholders}) ORDER BY id", doc_ids
    ):
        line_groups[line["doc"]].append(line)
    for item in rows(con, f"SELECT doc,marks FROM administrative_marks WHERE doc IN ({placeholders}) ORDER BY event_id", doc_ids):
        mark_groups[item["doc"]].extend(json.loads(item["marks"]))
    return {
        doc_id: (group, line_groups[doc_id], mark_groups[doc_id])
        for doc_id, group in task_groups.items()
    }


def add_summaries(con, items):
    projections = committed_projections(con, [doc["id"] for doc in items])
    for doc in items:
        committed = projections.get(doc["id"])
        if committed:
            doc["subjects"] = subject_results(doc["status"], *committed)
            doc["stage"] = stage(doc)


def private_projection(con, doc, user):
    tasks, lines, marks = committed_projections(con, [doc["id"]])[doc["id"]]
    mine = rows(
        con,
        """SELECT id,kind,subject,version,marks,reason FROM approval_tasks
           WHERE doc=? AND uid=? AND state='pending' ORDER BY id""",
        (doc["id"], user["id"]),
    )
    if doc["status"] != "pending":
        mine = []
    for task in mine:
        task["marks"] = json.loads(task["marks"])
    visible_lines = []
    for line in lines:
        bounds = {key: line[key] for key in ("id", "subject", "page", "x0", "y0", "x1", "y1")}
        bounds["cancelled"] = subjects.line_cancelled(line, marks)
        visible_lines.append(bounds)
    return {
        "stage": stage(doc),
        "subjects": subject_results(doc["status"], tasks, lines, marks),
        "lines": visible_lines,
        "committed_marks": marks,
        "tasks": mine,
    }


def decision_events(con, doc, user):
    events = rows(
        con,
        """SELECT e.rev,e.step,e.action,a.label actor,e.actor actor_id,
                  p.label principal,e.delegation,e.reason,e.at,COALESCE(t.kind,old.kind) kind,COALESCE(t.subject,old.subject) subject,
                  CASE WHEN e.action='approve' AND COALESCE(t.marks,a0.marks)<>'[]' THEN '일부 승인' END label, a0.event_id IS NOT NULL archived
           FROM events e JOIN users a ON a.id=e.actor
           LEFT JOIN users p ON p.id=e.principal
           LEFT JOIN approval_tasks t ON t.event_id=e.id
           LEFT JOIN decision_archive a0 ON a0.event_id=e.id
           LEFT JOIN approval_tasks old ON old.id=a0.task
           WHERE e.doc=? ORDER BY e.id DESC""",
        (doc["id"],),
    )
    # Having a future assignment does not grant access to earlier stages' private reasons.
    assigned = con.execute(
        """SELECT kind FROM approval_tasks WHERE doc=? AND uid=?
           AND state IN ('pending','approved','rejected')""",
        (doc["id"], user["id"]),
    )
    level = max((LEVEL[r["kind"]] for r in assigned), default=0)
    for event in events:
        actor = event.pop("actor_id")
        if (
            user["role"] != "admin"
            and event["kind"]
            and actor != user["id"]
            and doc["owner"] != user["id"]
            and level <= LEVEL[event["kind"]]
        ):
            event["reason"] = ""
    return events


def render_marks(body, lines, marks):
    if not marks:
        return body
    page_for_line = {line["id"]: line["page"] for line in lines}
    with pdf.open(stream=body, filetype="pdf") as document:
        for mark in marks:
            page = document[page_for_line[mark["line"]]]
            w, h = page.rect.width, page.rect.height
            y = h * mark["y"]
            page.draw_line(
                (mark["x"] * w, y), (mark["end"] * w, y),
                color=(0.72, 0.1, 0.1), width=w * 0.0025,
            )
        return document.tobytes(garbage=4, deflate=True, no_new_id=True)
