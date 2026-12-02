import os

import pymupdf as pdf

from . import flow, school_admin, school_reads, subjects
from .db import Issue, database, now, rows

LABELS = {
    "submit": "제출 완료",
    "routed": "결재선 확정",
    "approve": "승인",
    "revise": "수정 요청",
    "reject": "반려",
    "resubmit": "수정본 재제출",
    "withdraw": "관리자 회수",
    "reset": "재결재 요청",
    "force_reject": "관리자 강제 거절",
    "transfer": "미결재 담당자 변경",
    "scan_correct": "스캔 인식값 확인·보정",
}


STATUS = """CASE WHEN m.withdrawn_at IS NOT NULL THEN 'withdrawn'
    WHEN d.status='approved' AND m.approved_at+604800<=:now THEN 'expired' ELSE d.status END"""
DOCS = " FROM docs d LEFT JOIN school_status m ON m.doc=d.id"
PRIVATE = DOCS + """ LEFT JOIN steps s ON s.doc=d.id AND s.seq=d.step
    LEFT JOIN users u ON u.id=s.uid LEFT JOIN users student ON student.id=d.owner"""
DOCUMENT_COLUMNS = f"""d.id,d.code,d.title,{STATUS} status,d.rev,d.updated,d.step,d.since,d.created,
    u.label handler,m.reapproval,m.approved_at+604800 expires_at"""


def list_scope(user, search, status, extra=None):
    t = now()
    filters = ["1=1"]
    args = {"now": t, "user": user["id"]}
    if user["role"] == "student":
        filters.extend(("d.owner=:user", "d.created>=:history"))
        args["history"] = school_admin.history_start(t)
    if user["role"] == "staff":
        filters.append(f"({STATUS}) NOT IN ('expired','withdrawn')")
        filters.append(
            """((d.status='pending' AND (s.uid=:user OR (:delegate AND EXISTS (SELECT 1 FROM delegates g
            WHERE g.principal=s.uid AND g.deputy=:user AND g.starts<=:now AND g.ends>:now AND g.revoked IS NULL))))
            OR (d.status='approved' AND EXISTS (SELECT 1 FROM events e WHERE e.doc=d.id AND e.action='approve' AND e.actor=:user))
            OR EXISTS (SELECT 1 FROM approval_tasks t WHERE t.doc=d.id AND t.uid=:user
                       AND t.state IN ('pending','approved','rejected')))"""
        )
        args["delegate"] = os.getenv("DICS_DELEGATION") == "1"
    if status == "overdue":
        filters.append("d.status='pending' AND d.since<=:overdue")
        args["overdue"] = t - 7200
    elif status == "reapproval":
        filters.append("d.status='pending' AND m.reapproval=1")
    elif status:
        filters.append(f"({STATUS})=:status")
        args["status"] = status
    if search:
        filter_text = "instr(lower(d.code),lower(:q))>0 OR instr(lower(d.title),lower(:q))>0"
        if user["role"] == "admin":
            filter_text += " OR instr(lower(student.label),lower(:q))>0 OR instr(student.login,:q)>0"
        filters.append("(" + filter_text + ")")
        args["q"] = search
    if extra and user["role"] == "admin":
        from . import reports
        reports.filters(extra, filters, args)
    return PRIVATE + " WHERE " + " AND ".join(filters), args


def list_docs(user, search, status, page, extra=None):
    base, args = list_scope(user, search, status, extra)
    with database() as con:
        count = con.execute("SELECT count(*)" + base, args).fetchone()[0]
        items = rows(con, "SELECT " + DOCUMENT_COLUMNS + base +
                     " ORDER BY d.updated DESC,d.id DESC LIMIT 30 OFFSET :offset",
                     {**args, "offset": page * 30})
        school_reads.add_summaries(con, items)
        return {"items": items, "total": count}


def board(search, status, page):
    t = now()
    with database() as con:
        base = DOCS + f""" WHERE ({STATUS}) NOT IN ('expired','withdrawn')
            AND (d.status NOT IN ('approved','rejected') OR d.updated>=:recent)"""
        args = {"now": t, "recent": t - 7 * 86400}
        counts = {r[0]: r[1] for r in con.execute(
            "SELECT " + STATUS + ",count(*)" + base + " GROUP BY 1", args)}
        if search:
            base += " AND instr(d.code,upper(:q))>0"
            args["q"] = search
        if status:
            base += f" AND ({STATUS})=:status"
            args["status"] = status
        items = rows(con, "SELECT d.id,d.code,d.step,m.reapproval," + STATUS + " status" +
                     base + " ORDER BY d.updated DESC,d.id DESC LIMIT 12 OFFSET :offset",
                     {**args, "offset": page * 12})
        school_reads.add_summaries(con, items)
        for item in items:
            del item["id"], item["step"]
            if not item["reapproval"]:
                del item["reapproval"]
        return {"items": items, "total": con.execute("SELECT count(*)" + base, args).fetchone()[0],
                "counts": counts, "asof": t}


def lifecycle(con, doc, user):
    meta = school_admin.flag(con, doc["id"])
    doc["status"] = school_admin.view_status(doc, meta)
    if user["role"] == "student" and doc["created"] < school_admin.history_start(now()):
        raise Issue("문서를 찾을 수 없습니다.", 404)
    if user["role"] == "staff" and doc["status"] in ("expired", "withdrawn"):
        raise Issue("문서를 찾을 수 없습니다.", 404)
    if meta.get("approved_at") is not None:
        doc["expires_at"] = meta["approved_at"] + school_admin.WEEK
    if meta.get("reapproval"):
        doc["reapproval"] = True
    return doc


def detail(user, doc_id):
    with database() as con:
        d = lifecycle(con, flow.get(con, doc_id), user)
        if flow.is_school(con, doc_id):
            school_reads.access(con, d, user)
            d["school"] = school_reads.private_projection(con, d, user)
            d["can_decide"] = bool(d["school"]["tasks"])
            d["can_revise"] = False
            d["steps"] = []
            d["events"] = school_reads.decision_events(con, d, user)
        else:
            flow.access(con, d, user)
            d["can_decide"] = bool(flow.actor_for(con, d, user))
            d["can_revise"] = d["owner"] == user["id"] and d["status"] in (
                "revision",
                "rejected",
            )
            d["steps"] = rows(
                con,
                "SELECT s.seq,u.label FROM steps s JOIN users u ON u.id=s.uid WHERE s.doc=? ORDER BY s.seq",
                (doc_id,),
            )
            d["events"] = rows(
                con,
                """SELECT e.rev,e.step,e.action,actor.label actor,p.label principal,e.delegation,e.reason,e.at
                FROM events e JOIN users actor ON actor.id=e.actor LEFT JOIN users p ON p.id=e.principal
                WHERE e.doc=? ORDER BY e.id DESC""",
                (doc_id,),
            )
        d["versions"] = rows(
            con,
            "SELECT rev,sha256,at,method FROM versions WHERE doc=? ORDER BY rev DESC",
            (doc_id,),
        )
        if user["role"] == "admin":
            owner = con.execute(
                "SELECT login FROM users WHERE id=?", (d["owner"],)
            ).fetchone()
            d["student"] = owner[0] if owner else ""
            if "school" in d:
                d["admin_tasks"] = rows(con, """SELECT t.id,t.kind,t.subject,t.state,t.finished,u.label
                    FROM approval_tasks t JOIN users u ON u.id=t.uid WHERE t.doc=? ORDER BY t.id""", (doc_id,))
        else:
            d.pop("hinted_login")
            d.pop("review")
        d.pop("owner")
        with pdf.open(
            stream=con.execute(
                "SELECT file FROM docs WHERE id=?", (doc_id,)
            ).fetchone()[0],
            filetype="pdf",
        ) as src:
            d["pages"] = len(src)
        return d


def file_data(user, doc_id, stamp=None, final=False, editing=False):
    with database() as con:
        d = lifecycle(con, flow.get(con, doc_id), user)
        school = flow.is_school(con, doc_id)
        if school:
            school_reads.access(con, d, user)
            if editing:
                raise Issue("이 기안서를 다시 신청하려면 새로 서명받아 접수해 주세요.", 403)
        else:
            flow.access(con, d, user)
        if stamp is not None:
            flow.check_stamp(d, {"stamp": stamp})
        if final and user["role"] == "student":
            raise Issue("공용 학생 화면에서는 미리보기를 이용해 주세요.", 403)
        if final and d["status"] != "approved":
            raise Issue("최종 승인 후 내려받을 수 있습니다.", 403)
        if editing and (
            d["owner"] != user["id"] or d["status"] not in ("revision", "rejected")
        ):
            raise Issue("본인 문서의 수정 가능 상태를 확인해 주세요.", 403)
        body = con.execute("SELECT file FROM docs WHERE id=?", (doc_id,)).fetchone()[0]
        if school:
            lines = rows(con, "SELECT id,page FROM approval_lines WHERE doc=?", (doc_id,))
            marks = subjects.committed_marks(con, doc_id)
            receipt = con.execute("SELECT input_hash FROM school_scan_receipts WHERE doc=?", (doc_id,)).fetchone()
            if receipt:
                d["input_sha256"] = receipt["input_hash"]
    if school:
        body = school_reads.render_marks(body, lines, marks)
    return body, d


def final_file(user, doc_id, archive=False):
    if archive and user["role"] != "admin":
        raise Issue("관리자 권한이 필요합니다.", 403)
    body, d = file_data(user, doc_id, final=not archive)
    info = detail(user, doc_id)
    if (info["stamp"], info["status"]) != (d["stamp"], d["status"]):
        raise Issue("결재 상태가 바뀌었습니다. 새로고침 후 다시 내려받아 주세요.", 409)
    with pdf.open(stream=body, filetype="pdf") as result:
        page = None
        y = 0

        def line(text, size=11):
            nonlocal y, page
            if page is None or y > 785:
                page = result.new_page(width=595, height=842)
                y = 50
            # Wrap even long unbroken Korean names and approval reasons.
            chunk = ""
            for char in text.replace("\n", " "):
                if (
                    pdf.get_text_length(chunk + char, fontname="korea", fontsize=size)
                    > 500
                ):
                    line(chunk, size)
                    chunk = ""
                chunk += char
            if page is None or y > 785:
                page = result.new_page(width=595, height=842)
                y = 50
            page.insert_text((42, y), chunk, fontname="korea", fontsize=size)
            y += size + 8

        from datetime import datetime, timezone, timedelta

        kst = timezone(timedelta(hours=9))
        line("DICS  기안서 보관 기록" if archive else "DICS  최종 승인 기록", 19)
        if info.get("expires_at"):
            line("사용 기한: " + datetime.fromtimestamp(info["expires_at"], kst).strftime("%Y-%m-%d %H:%M KST"))
        if archive:
            line("처리 상태: " + {"approved":"최종 승인", "expired":"기한 만료", "pending":"결재 대기",
                 "withdrawn":"회수", "rejected":"거절"}.get(info["status"], info["status"]))
        line(info["title"], 14)
        line(f'접수번호 {d["code"]}  |  최종 개정 {d["rev"]}')
        if "input_sha256" in d:
            line("접수 원본 SHA-256 " + d["input_sha256"], 8)
        else:
            line("보관 스캔 SHA-256 " + info["versions"][0]["sha256"], 8)
        if "school" in info:
            usage = {
                "allowed": "사용 가능",
                "partial": "취소선 제외 사용 가능",
                "denied": "최종 사용 불가",
                "pending": "결재 대기",
            }
            for subject in info["school"]["subjects"]:
                line(f'{subject["name"]} · {usage[subject["use"]]}')

        for event in reversed(info["events"]):
            date = datetime.fromtimestamp(event["at"], kst).strftime("%Y-%m-%d %H:%M")
            context = event.get("subject") or {
                "manager": "담당 선생님", "principal": "교장 선생님"
            }.get(event.get("kind"), "")
            action_label = event.get("label") or LABELS.get(event["action"], event["action"])
            line(
                f'{context + " · " if context else ""}{date} KST  ·  v{event["rev"]}  ·  '
                f'{event["step"]}단계  ·  {action_label}  ·  {event["actor"]}'
            )
            if event["delegation"]:
                line("대리 승인 · 원 담당자 " + event["principal"])
            if event["reason"]:
                line(event["reason"])
        return result.tobytes(garbage=4, deflate=True), d["code"]
