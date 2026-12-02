from datetime import datetime
from io import BytesIO
import unittest
from unittest.mock import patch

from openpyxl import load_workbook

from approval import queries, reports
from approval.db import Issue, database
from approval.school_admin import SEOUL
from tests.support import Fixture


def stamp(day):
    return int(datetime.fromisoformat(day).replace(tzinfo=SEOUL).timestamp())


class ReportTests(unittest.TestCase):
    def setUp(self):
        self.fx = Fixture()
        self.addCleanup(self.fx.close)
        self.users = self.fx.users
        self.admin = self.users["office"]
        self.monday = stamp("2026-11-30")
        clock = patch("approval.queries.now", return_value=stamp("2026-12-20"))
        clock.start()
        self.addCleanup(clock.stop)

    def doc(self, con, code, at, student="2601", status="pending", title="기안서"):
        owner = self.users[student]
        return con.execute("""INSERT INTO docs(
            code,owner,core_student_id,title,status,since,created,updated,submitter,nonce,step,file)
            VALUES(?,?,?,?,?,?,?,?,?,?,1,X'01')""",
            (code, owner["id"], owner["core_student_id"], title, status,
             at, at, at, owner["id"], code)).lastrowid

    def event(self, con, doc, login, at, action):
        return con.execute("INSERT INTO events(doc,rev,step,action,actor,at) VALUES(?,1,1,?,?,?)",
                           (doc, action, self.users[login]["id"], at)).lastrowid

    def test_filtered_inventory_counts_and_korean_periods(self):
        self.fx.school()
        teacher = self.users["teacher"]["id"]
        with database(True) as con:
            doc = self.doc(con, "MON", self.monday)
            con.execute("INSERT INTO school_status(doc,classroom,grade,section) VALUES(?,'G11-A',11,'A')", (doc,))
            con.execute("""INSERT INTO approval_tasks(doc,kind,subject,uid,state)
                           VALUES(?,'subject','수학',?,'pending')""", (doc, teacher))
            for _ in range(2):
                con.execute("""INSERT INTO approval_lines(doc,subject,page,x0,y0,x1,y1,ink)
                            VALUES(?,'수학',0,0,0,0.5,0.5,'[]')""", (doc,))
            self.doc(con, "SUN", self.monday - 1)
            dec = self.doc(con, "DEC", self.monday + 86400, student="2602", status="approved")
            con.execute("INSERT INTO school_status(doc,approved_at) VALUES(?,?)", (dec,self.monday + 86400))
        params = dict(teacher=str(teacher), subject="수학", grade="11", classroom="A", start="2026-11-30",
                      end="2026-11-30", q="2601", status="pending")
        report = reports.summary(self.admin, params)
        self.assertEqual(["MON"], [r["code"] for r in report["items"]])
        self.assertEqual(1, queries.list_docs(self.admin, params["q"], params["status"], 0, params)["total"])
        self.assertEqual([{"student_no":"2601","name":"2601","count":1}], report["students"])
        self.assertEqual("수학", report["items"][0]["subjects"])
        self.assertEqual(1, reports.summary(self.admin,{**params, "classroom":"G11-A"})["total"])
        self.assertEqual(1, reports.summary(self.admin, {"status":"expired","grade":"2","classroom":"2-2"})["total"])
        self.assertEqual(0, reports.summary(self.admin, {**params, "subject":"수"})["total"])
        self.assertEqual([{"period":"2026-11-30","count":2},{"period":"2026-11-23","count":1}],
                         reports.summary(self.admin, {"period":"week"})["intake"])
        self.assertEqual([{"period":"2026-12","count":1},{"period":"2026-11","count":2}],
                         reports.summary(self.admin, {"period":"month"})["intake"])
        self.assertEqual(3, len(reports.summary(self.admin, {})["intake"]))

    def test_turnaround_credits_completed_cycles_to_actual_reviewer(self):
        teacher, deputy = self.users["teacher"]["id"], self.users["deputy"]["id"]
        with database(True) as con:
            doc = self.doc(con, "CYCLES", self.monday)
            first = self.event(con, doc, "teacher", self.monday + 300, "approve")
            current = self.event(con, doc, "deputy", self.monday + 2400, "reject")
            task = con.execute("""INSERT INTO approval_tasks(doc,kind,subject,uid,state,started,finished,event_id)
                           VALUES(?,'subject','수학',?,'rejected',?,?,?)""",
                           (doc, deputy,self.monday + 1800,self.monday + 2400,current)).lastrowid
            con.execute("""INSERT INTO decision_archive(event_id,task,marks,reason,state,started)
                           VALUES(?,?,'[]','','approved',?)""", (first,task,self.monday))
            self.event(con, doc, "office", self.monday + 4000, "force_reject")
            legacy = self.doc(con, "LEGACY", self.monday)
            self.event(con, legacy, "office", self.monday + 30, "routed")
            self.event(con, legacy, "teacher", self.monday + 930, "approve")
        stats = reports.summary(self.admin,{})["teachers"]
        self.assertEqual([(teacher,2,10.0),(deputy,1,10.0)],
                         [(r["id"],r["decisions"],r["average_minutes"]) for r in stats])
        filtered = reports.summary(self.admin,{"teacher":str(teacher)})
        self.assertEqual(2, filtered["total"])
        self.assertEqual([teacher], [r["id"] for r in filtered["teachers"]])

    def test_workbook_all_filtered_pages_and_literal_cells(self):
        title = '=HYPERLINK("https://example.invalid")'
        with database(True) as con:
            for i in range(101):
                self.doc(con, str(i), self.monday, title=title)
            self.doc(con, "EXCLUDED", self.monday - 1)
        params = {"start":"2026-11-30","page":"1"}
        self.assertEqual(1, len(reports.summary(self.admin, params)["items"]))
        book = load_workbook(BytesIO(reports.workbook(self.admin, params)))
        self.addCleanup(book.close)
        docs = book["기안서"]
        self.assertEqual(102, docs.max_row)
        self.assertEqual(title,docs["F2"].value)
        self.assertEqual("s",docs["F2"].data_type)
        self.assertEqual(datetime(2026,11,30),docs["I2"].value)
        self.assertEqual(101,book["학생별 제출"]["C2"].value)
        self.assertEqual(101,book["기간별 접수"]["B2"].value)

    def test_permissions_and_invalid_filters(self):
        for role in ("2601", "teacher"):
            for read in (reports.summary,reports.workbook):
                with self.subTest(reader=role,read=read.__name__), self.assertRaises(Issue) as e:
                    read(self.users[role], {})
                self.assertEqual(403,e.exception.status)
        for params in ({"start":"2026-02-30"}, {"start":"2026-12-01","end":"2026-11-30"},
                       {"teacher":"other"}, {"grade":"0"}, {"period":"year"}, {"page":"nan"}):
            with self.subTest(params=params), self.assertRaises(Issue):
                reports.summary(self.admin,params)
