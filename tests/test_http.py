import asyncio
import base64
import unittest
from unittest.mock import patch

from aiohttp import CookieJar
from aiohttp.test_utils import TestClient, TestServer

from approval import flow, identity, scans
from approval.db import Issue, database, now
from approval.web import app
from tests.support import Fixture


class HttpWorkflow(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.f = Fixture()
        self.addCleanup(self.f.close)
        self.origin = "http://127.0.0.1:8080"
        self.client = TestClient(
            TestServer(app(self.origin, worker=False)),
            cookie_jar=CookieJar(unsafe=True),
        )
        await self.client.start_server()
        self.addAsyncCleanup(self.client.close)

    async def post(self, url, data):
        return await self.client.post(url, json=data, headers={"Origin": self.origin})

    async def login(self, person):
        role = self.f.users[person]["role"]
        res = await self.post(
            "/api/login",
            {
                "role": role,
                "login": person,
                "password": self.f.pin if role == "student" else self.f.secret,
            },
        )
        self.assertEqual(res.status, 200)

    def archived(self, person, title="Computer Lab", nonce="before-migration"):
        return flow.submit(
            self.f.users[person],
            nonce,
            scans.scan(self.f.pdf(title=title), title + ".pdf"),
        )

    async def test_archived_roundtrip_and_public_private_boundary(self):
        self.assertEqual((await self.client.get("/api/admin")).status, 401)
        await self.login("2601")
        receipt = self.archived("2601")
        path = "/api/docs/" + str(receipt["id"])
        await self.login("teacher")
        detail = await (await self.client.get(path)).json()
        self.assertEqual(
            (
                await self.client.get(path + "/page.png?v=" + str(detail["stamp"]))
            ).content_type,
            "image/png",
        )
        res = await self.post(
            path + "/decision",
            {"action": "revise", "reason": "개인 수정 내용", "stamp": detail["stamp"]},
        )
        self.assertEqual(res.status, 200)
        await self.login("2602")
        for endpoint in (path, path + "/page.png?v=3", path + "/print.pdf"):
            self.assertEqual((await self.client.get(endpoint)).status, 404)
        self.assertEqual((await self.client.get("/api/admin")).status, 403)
        await self.login("2601")
        detail = await (await self.client.get(path)).json()
        self.assertEqual(detail["events"][0]["reason"], "개인 수정 내용")
        r = await self.post(
            path + "/revision",
            {
                "stamp": detail["stamp"],
                "marks": [
                    {"kind": "strike", "page": 0, "x": 0.1, "y": 0.2, "end": 0.4}
                ],
            },
        )
        self.assertEqual(r.status, 200, await r.text())
        public = await (await self.client.get("/api/board")).json()
        self.assertEqual(
            public["items"], [{"code": receipt["code"], "status": "pending"}]
        )
        await self.post("/api/logout", {})
        self.assertEqual((await self.client.get(path)).status, 401)

    async def test_polling_does_not_extend_kiosk_session(self):
        await self.login("2601")
        touched = now()
        with database(True) as con:
            con.execute("UPDATE sessions SET touched=?", (touched,))
        with patch.object(identity, "now", return_value=touched + 29):
            self.assertEqual((await self.client.get("/api/docs")).status, 200)
        with patch.object(identity, "now", return_value=touched + 30):
            self.assertEqual((await self.client.get("/api/docs")).status, 401)

    async def test_new_intake_retries_are_bound_to_the_original_file(self):
        self.f.school()
        await self.login("2601")
        upload = {
            "nonce": "retry",
            "filename": "Computer Lab.pdf",
            "file": base64.b64encode(self.f.school_pdf()).decode(),
        }
        first = await self.post("/api/docs", upload)
        self.assertEqual(first.status, 201, await first.text())
        receipt = await first.json()
        replay = await self.post("/api/docs", upload)
        self.assertEqual(replay.status, 201, await replay.text())
        self.assertEqual(await replay.json(), receipt)
        changed = base64.b64encode(
            self.f.school_pdf([("수학", "New activity")])
        ).decode()
        for edits in ({"file": changed}, {"filename": "다른 양식.pdf"}):
            response = await self.post("/api/docs", upload | edits)
            self.assertEqual(response.status, 409, await response.text())
        listing = await (await self.client.get("/api/docs")).json()
        self.assertEqual((listing["total"], listing["items"][0]["rev"]), (1, 1))

    async def test_admin_can_classify_archived_intake_during_roster_outage(self):
        student_doc = self.archived("2601", "Other form")
        await self.login("office")
        with patch.object(
            identity, "lookup", side_effect=Issue("명부 조회 지연", 503)
        ) as lookup:
            staff_doc = self.archived("office", "Other form")
            lookup.reset_mock()
            path = "/api/docs/" + str(student_doc["id"])
            detail = await (await self.client.get(path)).json()
            selection = {"stamp": detail["stamp"], "student": "2601", "route": 1}
            self.assertEqual(
                (
                    await self.post(path + "/route", selection | {"student": "2602"})
                ).status,
                400,
            )
            self.assertEqual((await self.post(path + "/route", selection)).status, 200)
            self.assertEqual((await self.post(path + "/route", selection)).status, 409)
            lookup.assert_not_called()
            staff_path = "/api/docs/" + str(staff_doc["id"])
            detail = await (await self.client.get(staff_path)).json()
            self.assertEqual(
                (
                    await self.post(
                        staff_path + "/route", selection | {"stamp": detail["stamp"]}
                    )
                ).status,
                503,
            )
            lookup.assert_called_once_with("2601")
        await self.login("2601")
        self.assertEqual((await self.client.get(staff_path)).status, 404)
        await self.login("teacher")
        detail = await (await self.client.get(path)).json()
        self.assertTrue(detail["can_decide"])
        with database() as con:
            self.assertEqual(
                con.execute("SELECT count(*) FROM outbox").fetchone()[0], 1
            )

    async def register(self, activities=None, nonce="subject-form"):
        payload = {
            "nonce": nonce,
            "filename": "학교 기안서.pdf",
            "file": base64.b64encode(self.f.school_pdf(activities)).decode(),
        }
        res = await self.post("/api/docs", payload)
        self.assertEqual(res.status, 201, await res.text())
        return "/api/docs/" + str((await res.json())["id"])

    async def detail(self, path):
        response = await self.client.get(path)
        self.assertEqual(response.status, 200, await response.text())
        return await response.json()

    async def decision(self, path, task, action, **extra):
        return await self.post(
            path + "/decision",
            {
                "task": task["id"],
                "version": task["version"],
                "action": action,
                "marks": task["marks"],
                **extra,
            },
        )

    async def schoolboard(self):
        result = await (await self.client.get("/api/board")).json()
        return {
            s["name"]: (s["state"], s["use"]) for s in result["items"][0]["subjects"]
        }

    async def test_new_registration_refuses_unsigned_forms_and_old_format(self):
        self.f.school()
        await self.login("2601")
        response = await self.client.get("/api/school/form.pdf")
        self.assertEqual(response.status, 200)
        self.assertTrue((await response.read()).startswith(b"%PDF"))
        for file in (
            self.f.school_pdf(signature=False),
            self.f.pdf(),
            self.f.school_pdf(student="2602"),
        ):
            response = await self.post(
                "/api/docs",
                {
                    "nonce": "correct-and-scan-again",
                    "filename": "Computer Lab.pdf",
                    "file": base64.b64encode(file).decode(),
                },
            )
            self.assertGreaterEqual(response.status, 400)
            self.assertLess(response.status, 500, await response.text())
        self.assertEqual(
            (await (await self.client.get("/api/board")).json())["total"], 0
        )
        await self.register(nonce="correct-and-scan-again")

    async def test_school_drafts_final_marks_and_private_review_through_principal(self):
        self.f.school()
        await self.login("2601")
        path = await self.register()
        student = await self.detail(path)
        initial_png = await (
            await self.client.get(path + "/page.png?v=" + str(student["stamp"]))
        ).read()
        self.assertEqual(
            await self.schoolboard(),
            {"과학": ("pending", "pending"), "수학": ("pending", "pending")},
        )

        await self.login("teacher")
        teacher = await self.detail(path)
        (math,) = teacher["school"]["tasks"]
        math_line = next(
            line for line in teacher["school"]["lines"] if line["subject"] == "수학"
        )
        science_line = next(
            line for line in student["school"]["lines"] if line["subject"] == "과학"
        )

        def mark(line):
            width = line["x1"] - line["x0"]
            return {
                "line": line["id"],
                "x": line["x0"] + width * 0.05,
                "end": line["x0"] + width * 0.12,
                "y": (line["y0"] + line["y1"]) / 2,
            }

        math_mark = mark(math_line)
        wrong = await self.decision(path, math, "save", marks=[mark(science_line)])
        self.assertIn(wrong.status, (400, 403))
        saved = await self.decision(
            path, math, "save", marks=[math_mark], reason="Private registrar example"
        )
        self.assertEqual(saved.status, 200, await saved.text())
        (fresh,) = (await self.detail(path))["school"]["tasks"]
        self.assertNotEqual(math["version"], fresh["version"])
        self.assertEqual((await self.decision(path, math, "complete")).status, 409)

        await self.login("2601")
        draft = await self.detail(path)
        self.assertEqual(draft["school"]["committed_marks"], [])
        self.assertNotIn("Private registrar example", str(draft))
        draft_png = await (
            await self.client.get(path + "/page.png?v=" + str(draft["stamp"]))
        ).read()
        self.assertEqual(draft_png, initial_png)
        await self.login("science")
        (science,) = (await self.detail(path))["school"]["tasks"]
        denied = await self.decision(path, fresh, "complete")
        self.assertIn(denied.status, (403, 404))
        await self.login("teacher")
        completed = await self.decision(
            path, fresh, "complete", reason="Private registrar example"
        )
        self.assertEqual(completed.status, 200, await completed.text())
        self.assertIn(
            (await self.decision(path, fresh, "save")).status, (403, 404, 409)
        )

        await self.login("2601")
        edited = await self.detail(path)
        self.assertEqual(len(edited["school"]["committed_marks"]), 1)
        self.assertIn("Private registrar example", str(edited["events"]))
        self.assertEqual((await self.schoolboard())["수학"], ("partial", "pending"))
        edited_png = await (
            await self.client.get(path + "/page.png?v=" + str(edited["stamp"]))
        ).read()
        self.assertNotEqual(edited_png, initial_png)
        await self.login("2602")
        for url in (
            path,
            path + "/print.pdf",
            path + "/page.png?v=" + str(edited["stamp"]),
        ):
            self.assertEqual((await self.client.get(url)).status, 404)

        await self.login("science")
        self.assertNotIn(
            "Private registrar example", str((await self.detail(path))["events"])
        )
        result = await self.decision(path, science, "reject", confirmed=True)
        self.assertEqual(result.status, 200, await result.text())
        await self.login("deputy")
        manager_view = await self.detail(path)
        self.assertIn("Private registrar example", str(manager_view["events"]))
        (manager,) = manager_view["school"]["tasks"]
        self.assertEqual(manager["kind"], "manager")
        result = await self.decision(path, manager, "complete")
        self.assertEqual(result.status, 200, await result.text())
        self.assertEqual((await self.schoolboard())["수학"][1], "pending")
        await self.login("principal")
        (principal,) = (await self.detail(path))["school"]["tasks"]
        result = await self.decision(path, principal, "complete")
        self.assertEqual(result.status, 200, await result.text())
        final = await self.detail(path)
        self.assertEqual(final["status"], "approved")
        self.assertEqual(
            await self.schoolboard(),
            {"수학": ("partial", "partial"), "과학": ("rejected", "denied")},
        )
        final_pdf = await self.client.get(path + "/print.pdf")
        self.assertEqual(final_pdf.status, 200)
        self.assertTrue((await final_pdf.read()).startswith(b"%PDF"))
        await self.post("/api/logout", {})
        public = await (await self.client.get("/api/board")).json()
        self.assertNotIn("Private registrar example", str(public))
        self.assertNotIn("marks", str(public))
        self.assertNotIn("2601", str(public["items"][0]["subjects"]))

    async def test_later_reviewers_can_cancel_more_but_keep_prior_strikes(self):
        self.f.school(same_teacher=True)
        await self.login("2601")
        path = await self.register()
        await self.login("teacher")
        view = (await self.detail(path))["school"]
        rows = {line["subject"]: line for line in view["lines"]}
        for task in view["tasks"]:
            self.assertEqual((await self.decision(path, task, "complete")).status, 200)

        def stroke(row, fraction):
            return {
                "line": row["id"],
                "x": row["x0"],
                "end": (
                    row["x1"]
                    if fraction == 1
                    else row["x0"] + (row["x1"] - row["x0"]) * fraction
                ),
                "y": (row["y0"] + row["y1"]) / 2,
            }

        await self.login("deputy")
        (manager,) = (await self.detail(path))["school"]["tasks"]
        science_strike = stroke(rows["과학"], 1)
        result = await self.decision(
            path,
            manager,
            "complete",
            marks=[science_strike],
            reason="Schedule conflict",
        )
        self.assertEqual(result.status, 200, await result.text())
        self.assertEqual((await self.schoolboard())["수학"], ("approved", "pending"))

        await self.login("principal")
        school = (await self.detail(path))["school"]
        (principal,) = school["tasks"]
        self.assertEqual(school["committed_marks"], [science_strike])
        result = await self.decision(path, principal, "save", marks=[science_strike])
        self.assertIn(result.status, (400, 403))
        math_strike = stroke(rows["수학"], 0.15)
        result = await self.decision(
            path, principal, "complete", marks=[math_strike], reason="Trim activity"
        )
        self.assertEqual(result.status, 200, await result.text())

        await self.login("2601")
        final = await self.detail(path)
        self.assertEqual(final["status"], "approved")
        self.assertEqual(
            final["school"]["committed_marks"], [science_strike, math_strike]
        )
        self.assertEqual(
            await self.schoolboard(),
            {"수학": ("approved", "partial"), "과학": ("approved", "denied")},
        )
        self.assertIn("Trim activity", str(final["events"]))
        self.assertIn("Schedule conflict", str(final["events"]))

    async def test_one_teacher_two_subjects_parallel_then_manager_rejects(self):
        self.f.school(same_teacher=True)
        await self.login("2601")
        path = await self.register()
        await self.login("teacher")
        tasks = (await self.detail(path))["school"]["tasks"]
        self.assertEqual({t["subject"] for t in tasks}, {"수학", "과학"})
        # Independent task versions permit simultaneous subject completions. Only one manager task starts.
        results = await asyncio.gather(
            *(self.decision(path, t, "complete") for t in tasks)
        )
        self.assertEqual([r.status for r in results], [200, 200])
        await self.login("deputy")
        (manager,) = (await self.detail(path))["school"]["tasks"]
        result = await self.decision(path, manager, "reject", confirmed=True)
        self.assertEqual(result.status, 200, await result.text())
        await self.login("2601")
        refused = await self.detail(path)
        self.assertEqual(refused["status"], "rejected")
        self.assertFalse(refused["can_revise"])
        self.assertEqual(
            await self.schoolboard(),
            {"수학": ("approved", "denied"), "과학": ("approved", "denied")},
        )
        self.assertGreaterEqual(
            (
                await self.post(
                    path + "/revision", {"stamp": refused["stamp"], "marks": []}
                )
            ).status,
            400,
        )
        await self.login("principal")
        self.assertEqual(
            (await (await self.client.get("/api/docs")).json())["total"], 0
        )

    async def test_confirm_full_strike_and_end_without_delivery_to_manager(self):
        self.f.school()
        await self.login("2601")
        path = await self.register([("수학", "Only subject")])
        await self.login("teacher")
        view = (await self.detail(path))["school"]
        (task,) = view["tasks"]
        (line,) = view["lines"]
        whole_line = {
            "line": line["id"],
            "x": line["x0"],
            "end": line["x1"],
            "y": (line["y0"] + line["y1"]) / 2,
        }
        check = await self.decision(path, task, "complete", marks=[whole_line])
        self.assertEqual(check.status, 200, await check.text())
        self.assertTrue((await check.json())["confirmation"])
        self.assertEqual((await self.schoolboard())["수학"][0], "pending")
        result = await self.decision(path, task, "reject", confirmed=True)
        self.assertEqual(result.status, 200, await result.text())
        await self.login("2601")
        self.assertEqual((await self.detail(path))["status"], "rejected")
        self.assertEqual((await self.schoolboard())["수학"], ("rejected", "denied"))
        await self.login("deputy")
        self.assertEqual(
            (await (await self.client.get("/api/docs")).json())["total"], 0
        )

    async def test_csrf_login_throttle_and_bad_file(self):
        self.f.school()
        r = await self.client.post(
            "/api/login", json={}, headers={"Origin": "https://example.invalid"}
        )
        self.assertEqual(r.status, 403)
        await self.login("2601")
        r = await self.post(
            "/api/docs", {"nonce": "bad", "filename": "scan.pdf", "file": "QQ=="}
        )
        self.assertEqual(r.status, 400)
        self.assertEqual(r.headers["Cache-Control"], "no-store")
        for _ in range(10):
            r = await self.post(
                "/api/login",
                {"role": "student", "login": "9999", "password": self.f.pin},
            )
            self.assertEqual(r.status, 401)
        r = await self.post(
            "/api/login", {"role": "student", "login": "9999", "password": self.f.pin}
        )
        self.assertEqual(r.status, 429)
