import json
import os
import unittest
from unittest.mock import patch

from approval import flow, google_login, identity, queries, school_admin, school_roster, subjects
from approval.db import Issue, database, now, rows
from tests.support import Fixture


class SchoolOperations(unittest.TestCase):
    def setUp(self):
        self.fx = Fixture()
        self.addCleanup(self.fx.close)
        self.fx.school()
        self.users = self.fx.users
        self.admin = self.users["office"]
        student = self.users["2601"]
        with database(True) as con:
            doc = subjects.create(
                con, student, "op-test", student["id"], self.fx.pdf(), "기안서",
                [dict(subject=name, page=0, x0=.2, x1=.8, y0=y, y1=y+.05)
                 for name, y in [("수학", .2), ("수학", .3), ("과학", .4)]],
                {"수학": self.users["teacher"]["id"], "과학": self.users["science"]["id"]},
                self.users["deputy"]["id"], self.users["principal"]["id"],
            )
            self.doc = doc["id"]
            con.execute("INSERT INTO school_status(doc,classroom) VALUES(?,'2-1')", (self.doc,))
            self.lines = rows(con, "SELECT * FROM approval_lines WHERE doc=? ORDER BY id", (self.doc,))

    def task(self, key):
        with database() as con:
            return dict(con.execute("SELECT * FROM approval_tasks WHERE doc=? AND (subject=? OR kind=?)",
                                    (self.doc, key, key)).fetchone())

    def act(self, login, key, action="complete", **data):
        task = self.task(key)
        return subjects.act(self.users[login], self.doc, dict(task=task["id"], version=task["version"],
                                                              action=action, **data))

    def review(self, op, scope, target=None, user=None):
        with database() as con:
            stamp = flow.get(con, self.doc)["stamp"]
        school_admin.review(user or self.admin, self.doc, dict(op=op, scope=scope, target=target,
                                                               stamp=stamp, confirmed=True, reason="학교 확인"))

    def approve(self):
        for login, key in [("teacher", "수학"), ("science", "과학"), ("deputy", "manager"), ("principal", "principal")]:
            self.act(login, key)

    def test_force_reject_keeps_other_drafts_and_requires_current_version_for_affected_task(self):
        first, second, science = self.lines
        math_draft = [subjects._whole_line(line) for line in [first, second]]
        self.act("teacher", "수학", "save", marks=math_draft, reason="검토 중")
        self.act("science", "과학", "save", marks=[subjects._whole_line(science)], reason="별도 검토")
        untouched = self.task("과학")
        old_math = self.task("수학")
        with self.assertRaises(Issue):
            self.review("force_reject", "line", first["id"], self.users["teacher"])
        self.review("force_reject", "line", first["id"])
        self.assertEqual(self.task("과학"), untouched)
        self.assertEqual(json.loads(self.task("수학")["marks"]), math_draft[1:])
        self.assertEqual(self.task("수학")["reason"], "검토 중")
        with self.assertRaises(Issue):
            subjects.act(self.users["teacher"], self.doc, dict(task=old_math["id"], version=old_math["version"],
                                                                action="complete", marks=[]))
        self.review("force_reject", "subject", "수학")
        self.assertEqual(self.task("수학")["state"], "rejected")
        self.act("science", "과학", marks=[])
        self.assertEqual(self.task("manager")["state"], "pending")
        self.review("force_reject", "all")
        self.assertEqual(queries.detail(self.admin, self.doc)["status"], "rejected")
        with self.assertRaises(Issue):
            self.review("reset", "all")

    def test_all_activity_rejected_after_admin_cancels_previously_approved_subject(self):
        self.act("teacher", "수학")
        self.review("force_reject", "subject", "수학")
        self.act("science", "과학", "reject", confirmed=True)
        self.assertEqual(queries.detail(self.admin, self.doc)["status"], "rejected")
        self.assertEqual(self.task("manager")["state"], "blocked")

    def test_pdf_rejects_a_concurrent_workflow_change(self):
        self.approve()
        read_detail = queries.detail

        def reopen(user, doc_id):
            self.review("reset", "stage", 3)
            return read_detail(user, doc_id)

        with patch.object(queries, "detail", side_effect=reopen), self.assertRaises(Issue) as error:
            queries.final_file(self.admin, self.doc)
        self.assertEqual(error.exception.status, 409)

    def test_reapproval_after_transfer_uses_replacement_and_archives_decisions(self):
        self.approve()
        old = self.task("수학")
        untouched = self.task("과학")
        new_user = self.users["science"]
        assignment = dict(classroom="2-1", subject="수학", uid=new_user["id"])
        school_roster.assign_teacher(self.admin, assignment)
        self.assertEqual(self.task("수학"), old)
        with database(True) as con:
            con.execute("UPDATE users SET active=0 WHERE id=?", (self.users["teacher"]["id"],))
        self.review("reset", "task", old["id"])
        current = self.task("수학")
        self.assertEqual((current["uid"], current["state"]), (new_user["id"], "pending"))
        self.assertEqual(self.task("과학"), untouched)
        self.assertEqual(self.task("manager")["state"], "blocked")
        self.assertEqual(self.task("principal")["state"], "blocked")
        detail = queries.detail(self.admin, self.doc)
        self.assertEqual(detail["status"], "pending")
        self.assertTrue(detail["reapproval"])
        self.assertNotIn("expires_at", detail)
        archived = [event for event in detail["events"] if event["archived"]]
        self.assertCountEqual([event["actor"] for event in archived], ["teacher", "deputy", "principal"])
        with database() as con:
            self.assertEqual(con.execute("SELECT started FROM decision_archive WHERE event_id=?",
                                         (old["event_id"],)).fetchone()[0], old["started"])
        with self.assertRaises(Issue):
            self.act("teacher", "수학")
        with self.assertRaises(Issue):
            self.act("science", "과학")
        for login, key in [("science", "수학"), ("deputy", "manager"), ("principal", "principal")]:
            self.act(login, key)
        self.assertEqual(queries.detail(self.admin, self.doc)["status"], "approved")

    def test_one_reopened_subject_does_not_notify_a_pending_sibling_again(self):
        sibling = self.task("과학")
        self.act("teacher", "수학")
        math = self.task("수학")
        with patch.object(school_admin, "now", return_value=sibling["started"]):
            self.review("reset", "task", math["id"])
        with database() as con:
            assigned = [row[0] for row in con.execute(
                "SELECT step FROM outbox WHERE doc=? AND kind LIKE 'assigned_reset_%'", (self.doc,)
            )]
        self.assertEqual(assigned, [math["id"]])
        self.assertEqual(self.task("과학"), sibling)

    def test_transfer_in_flight_invalidates_previous_teacher_draft(self):
        self.act("teacher", "수학", "save", marks=[subjects._whole_line(self.lines[0])], reason="개인 메모")
        old = self.task("수학")
        data = dict(classroom="2-1", subject="수학", uid=self.users["science"]["id"])
        with self.assertRaises(Issue):
            school_roster.assign_teacher(self.users["teacher"], data)
        school_roster.assign_teacher(self.admin, data)
        task = self.task("수학")
        self.assertEqual((task["uid"], task["marks"], task["reason"]), (data["uid"], "[]", ""))
        self.assertGreater(task["version"], old["version"])
        with self.assertRaises(Issue):
            self.act("teacher", "수학")
        self.act("science", "수학")

    def test_expiry_begins_at_principal_decision_and_restricts_detail_and_downloads(self):
        self.act("teacher", "수학")
        self.act("science", "과학")
        self.act("deputy", "manager")
        approved_at = now() + 14 * 86400
        with patch.object(school_admin, "now", return_value=approved_at):
            self.assertEqual(queries.detail(self.admin, self.doc)["status"], "pending")
        with patch.object(subjects, "now", return_value=approved_at):
            self.act("principal", "principal")
        deadline = approved_at + school_admin.WEEK
        for t, status in [(deadline - 1, "approved"), (deadline, "expired")]:
            with self.subTest(t=t), patch.object(queries, "now", return_value=t), patch.object(school_admin, "now", return_value=t):
                detail = queries.detail(self.users["2601"], self.doc)
                self.assertEqual((detail["status"], detail["expires_at"]), (status, deadline))
                self.assertEqual(queries.list_docs(self.admin, "", status, 0)["total"], 1)
                self.assertEqual(queries.board("", "", 0)["total"], int(status == "approved"))
                if status == "expired":
                    with self.assertRaises(Issue):
                        queries.detail(self.users["principal"], self.doc)
                    with self.assertRaises(Issue):
                        queries.file_data(self.admin, self.doc, final=True)
                    with self.assertRaises(Issue):
                        self.review("reset", "all")
        cutoff = approved_at + 50 * 86400
        with patch.object(queries, "now", return_value=cutoff), patch.object(school_admin, "now", return_value=cutoff):
            self.assertEqual(queries.list_docs(self.users["2601"], "", "", 0)["total"], 0)
            with self.assertRaises(Issue):
                queries.file_data(self.users["2601"], self.doc)
            self.assertEqual(queries.list_docs(self.admin, "", "", 0)["total"], 1)


class GoogleLogin(unittest.TestCase):
    def setUp(self):
        self.fx = Fixture()
        self.addCleanup(self.fx.close)
        self.origin = "https://school.example"
        env = patch.dict(os.environ, {"GOOGLE_CLIENT_ID": "client", "GOOGLE_CLIENT_SECRET": "test-secret"})
        env.start()
        self.addCleanup(env.stop)
        self.teacher = self.fx.users["teacher"]
        with database(True) as con:
            con.execute("UPDATE users SET email='teacher@gmail.com' WHERE id=?", (self.teacher["id"],))

    def open_login(self, role="staff"):
        return google_login.start(role, self.origin)[0]

    def finish(self, state, **overrides):
        claims = {"sub": "google-id", "nonce": state, "email_verified": True, "email": "teacher@gmail.com"}
        with patch.object(google_login, "exchange", return_value=claims | overrides):
            return google_login.finish(state, state, "code", self.origin)

    def test_bound_nonce_role_personal_allowlist_and_one_time_session(self):
        state = self.open_login()
        with self.assertRaises(Issue):
            google_login.finish(state, "other", "code", self.origin)
        token = self.finish(state)
        self.assertEqual(identity.session(token)["id"], self.teacher["id"])
        with self.assertRaises(Issue):
            self.finish(state)
        for claims in [{"sub": "other-id"}, {"nonce": "other"}, {"email_verified": False},
                       {"email": "unknown@gmail.com"}, {"email": "other@school.example"}]:
            with self.subTest(claims=claims), self.assertRaises(Issue):
                self.finish(self.open_login(), **claims)
        with self.assertRaises(Issue):
            self.finish(self.open_login("admin"))
        with database(True) as con:
            con.execute("UPDATE users SET active=0 WHERE id=?", (self.teacher["id"],))
        with self.assertRaises(Issue):
            identity.session(token)
        with self.assertRaises(Issue):
            self.finish(self.open_login())
