"""Admin reports share the document inventory's filters and KST date boundaries."""

from datetime import date, datetime, time
from io import BytesIO
import re

from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter

from . import admin, queries
from .db import Issue, database, rows
from .school_admin import SEOUL

# The historical roster is the only available fallback for requests predating class snapshots.
ROOM = """COALESCE(m.classroom, (
 SELECT j.value FROM school_directory sd, json_each(sd.config,'$.students') j
 WHERE j.key=student.login LIMIT 1
))"""
GRADE = f"COALESCE(m.grade,CAST(ltrim({ROOM},'gG ') AS INTEGER))"
PERIODS = {
    "day": "date(created,'unixepoch','+9 hours')",
    "week": "date(created,'unixepoch','+9 hours','-6 days','weekday 1')",
    "month": "strftime('%Y-%m',created,'unixepoch','+9 hours')",
}
STATUS_LABELS = {
    "submitted": "제출 완료", "pending": "결재 대기", "revision": "수정 요청", "approved": "최종 승인",
    "rejected": "거절", "expired": "만료", "withdrawn": "회수", "reapproval": "재결재",
}
DOC_COLUMNS = f"""d.id,d.code,d.title,d.created,d.owner,student.login student_no,student.label name,
    {ROOM} classroom,{GRADE} grade,m.section,
    CASE WHEN d.status='pending' AND m.reapproval=1 THEN 'reapproval' ELSE {queries.STATUS} END status,
    m.approved_at,m.approved_at+604800 expires_at"""


def _date(value):
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise Issue("날짜를 YYYY-MM-DD 형식으로 입력해 주세요.")
    try:
        return datetime.combine(date.fromisoformat(value), time.min, SEOUL)
    except ValueError as exc:
        raise Issue("유효한 날짜를 입력해 주세요.") from exc


def filters(params, conditions, bindings):
    """Extend the existing list query using only validated, bound values."""
    if classroom := params.get("classroom"):
        conditions.append(f"({ROOM}=:classroom OR m.section=:classroom)")
        bindings["classroom"] = classroom
    if grade := params.get("grade"):
        if not re.fullmatch(r"(?:[1-9]|1[0-2])", str(grade)):
            raise Issue("학년은 1~12로 입력해 주세요.")
        conditions.append(GRADE + "=:grade")
        bindings["grade"] = int(grade)
    if subject := params.get("subject"):
        conditions.append("EXISTS (SELECT 1 FROM approval_lines l WHERE l.doc=d.id AND l.subject=:subject)")
        bindings["subject"] = subject
    if teacher := params.get("teacher"):
        if not re.fullmatch(r"[1-9][0-9]{0,17}", str(teacher)):
            raise Issue("결재 선생님을 선택해 주세요.")
        conditions.append("""(EXISTS (SELECT 1 FROM approval_tasks t WHERE t.doc=d.id AND t.uid=:teacher)
            OR EXISTS (SELECT 1 FROM steps ls WHERE ls.doc=d.id AND ls.uid=:teacher)
            OR EXISTS (SELECT 1 FROM events e WHERE e.doc=d.id AND e.actor=:teacher AND e.action IN ('approve','reject')))""")
        bindings["teacher"] = int(teacher)
    start, end = params.get("start"), params.get("end")
    if start:
        bindings["start"] = int(_date(start).timestamp())
        conditions.append("d.created>=:start")
    if end:
        # Integer arithmetic also handles 9999-12-31 without overflowing datetime.
        bindings["end"] = int(_date(end).timestamp()) + 86400
        conditions.append("d.created<:end")
    if start and end and bindings["start"] >= bindings["end"]:
        raise Issue("시작일이 종료일보다 늦습니다.")


def _base(user, params):
    admin.ensure(user)
    period = params.get("period", "day")
    if period not in PERIODS:
        raise Issue("통계 단위는 일·주·월 중 하나를 선택해 주세요.")
    query, args = queries.list_scope(user, params.get("q", "")[:160], params.get("status", ""), params)
    cte = f"WITH selected AS (SELECT {DOC_COLUMNS} {query}) "
    return cte, args, period


# Use the decision's actual actor. Administrators' forced rejections do not count
# toward a teacher's turnaround, and same-teacher parallel tasks remain distinct.
TEACHERS = """
, times AS (
 SELECT e.actor AS reviewer,t.finished-t.started AS elapsed
 FROM selected s JOIN approval_tasks t ON t.doc=s.id JOIN events e ON e.id=t.event_id
 WHERE e.action IN ('approve','reject') AND t.finished>=t.started
 UNION ALL
 SELECT e.actor,e.at-a.started
 FROM selected s JOIN events e ON e.doc=s.id JOIN decision_archive a ON a.event_id=e.id
 WHERE e.action IN ('approve','reject') AND e.at>=a.started
 UNION ALL
 SELECT e.actor,e.at-(SELECT prev.at FROM events prev WHERE prev.doc=e.doc AND prev.id<e.id
    AND prev.action IN ('routed','resubmit','approve') ORDER BY prev.id DESC LIMIT 1)
 FROM selected s JOIN events e ON e.doc=s.id
 WHERE e.action IN ('approve','reject') AND NOT EXISTS (SELECT 1 FROM approval_tasks t WHERE t.doc=s.id)
)
SELECT u.id,u.label name,count(*) decisions,round(avg(elapsed)/60.,1) average_minutes
FROM times JOIN users u ON u.id=reviewer
WHERE elapsed>=0 AND u.role='staff' AND (:selected_teacher IS NULL OR u.id=:selected_teacher)
GROUP BY u.id,u.label ORDER BY decisions DESC,u.label,u.id
"""

ITEMS = """SELECT s.*, (
 SELECT group_concat(subject, ', ') FROM (
  SELECT t.subject FROM approval_tasks t WHERE t.doc=s.id AND t.kind='subject' ORDER BY t.id
 )
) subjects FROM selected s ORDER BY created DESC,id DESC"""


def _stats(con, cte, args, period):
    students = rows(con, cte + """
        SELECT student_no,name,count(*) count FROM selected WHERE owner IS NOT NULL
        GROUP BY owner,student_no,name ORDER BY count DESC,student_no,name""", args)
    intake = rows(con, cte + f"""
        SELECT {PERIODS[period]} period,count(*) count FROM selected GROUP BY 1 ORDER BY 1 DESC""", args)
    teachers = rows(con, cte + TEACHERS, {**args, "selected_teacher": args.get("teacher")})
    return {"students": students, "intake": intake, "teachers": teachers, "period": period,
            "total": sum(row["count"] for row in intake)}


def summary(user, params):
    cte, args, period = _base(user, params)
    try:
        page = max(0, min(int(params.get("page", 0)), 1_000_000))
    except (TypeError, ValueError) as exc:
        raise Issue("페이지 번호를 확인해 주세요.") from exc
    with database() as con:
        result = _stats(con, cte, args, period)
        result["items"] = rows(con, cte + ITEMS + " LIMIT 100 OFFSET :offset", {**args, "offset": page * 100})
        result["page"] = page
        return result


def _cell(sheet, value):
    if not isinstance(value, str):
        return value
    cell = WriteOnlyCell(sheet, value=ILLEGAL_CHARACTERS_RE.sub("", value)[:32767])
    cell.data_type = "s"
    return cell


def _sheet(book, name, headings, data):
    sheet = book.create_sheet(name)
    sheet.freeze_panes = "A2"
    for index, (_, width) in enumerate(headings, 1):
        sheet.column_dimensions[get_column_letter(index)].width = width
    header = []
    for heading, _ in headings:
        cell = WriteOnlyCell(sheet, value=heading)
        cell.font = Font(bold=True, color="145550")
        header.append(cell)
    sheet.append(header)
    for entry in data:
        sheet.append([_cell(sheet, value) for value in entry])


def _kst(stamp):
    if stamp is None:
        return None
    # Excel datetime cells are timezone-naive. Sheet headers explicitly identify KST.
    return datetime.fromtimestamp(stamp, SEOUL).replace(tzinfo=None)


def workbook(user, params):
    cte, args, period = _base(user, params)
    book = Workbook(write_only=True)
    with database() as con:
        result = _stats(con, cte, args, period)
        docs = con.execute(cte + ITEMS, args)
        _sheet(book, "기안서", [
            ("접수번호", 18), ("학번", 12), ("성명", 18), ("학년", 9), ("학급", 15),
            ("제목", 28), ("과목", 32), ("상태", 15), ("접수 시각 (한국)", 23),
            ("최종 승인 (한국)", 23), ("만료 시각 (한국)", 23),
        ], ((d["code"], d["student_no"], d["name"], d["grade"] or None, d["classroom"], d["title"],
             d["subjects"], STATUS_LABELS.get(d["status"], d["status"]), _kst(d["created"]),
             _kst(d["approved_at"]), _kst(d["expires_at"])) for d in docs))
        _sheet(book, "학생별 제출", [("학번", 12), ("성명", 20), ("제출 건수", 16)],
               ((r["student_no"], r["name"], r["count"]) for r in result["students"]))
        _sheet(book, "결재 소요 시간", [("선생님", 22), ("결재 건수", 15), ("평균 소요 시간 (분)", 27)],
               ((r["name"], r["decisions"], r["average_minutes"]) for r in result["teachers"]))
        bucket = {"day": "일자", "week": "주 시작일 (월요일)", "month": "월"}[period]
        _sheet(book, "기간별 접수", [(bucket, 25), ("접수 건수", 16)],
               ((r["period"], r["count"]) for r in result["intake"]))
    output = BytesIO()
    book.save(output)
    return output.getvalue()
