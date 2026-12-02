import base64
import unittest
from unittest.mock import patch

from aiohttp import CookieJar
from aiohttp.test_utils import TestClient, TestServer

from approval import identity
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

    async def test_http_roundtrip_and_public_private_boundary(self):
        self.assertEqual((await self.client.get("/api/admin")).status, 401)
        await self.login("2601")
        payload = {
            "nonce": "http1",
            "filename": "사용신청.pdf",
            "file": base64.b64encode(self.f.pdf()).decode(),
        }
        d = await self.post("/api/docs", payload)
        self.assertEqual(d.status, 201, await d.text())
        receipt = await d.json()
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

    async def test_office_password_change_preserves_existing_request(self):
        await self.login("2601")
        result = await self.post("/api/docs", {
            "nonce": "rotation", "filename": "Computer Lab.pdf",
            "file": base64.b64encode(self.f.pdf()).decode(),
        })
        self.assertEqual(result.status, 201)
        url = "/api/docs/" + str((await result.json())["id"])
        new = self.f.secret + "-new"
        data = {"current": self.f.secret, "new": new, "confirm": new}
        endpoint = "/api/account/password"
        self.assertEqual((await self.post(endpoint, data)).status, 403)
        await self.login("office")
        before = await (await self.client.get(url)).json()
        self.assertEqual((await self.post(endpoint, data | {"current": "wrong"})).status, 403)
        self.assertEqual((await self.post(endpoint, data | {"confirm": ""})).status, 400)
        self.assertEqual((await self.post(endpoint, data)).status, 200)
        self.assertEqual((await self.client.get("/api/admin")).status, 401)
        login = {"role": "admin", "login": "office", "password": self.f.secret}
        self.assertEqual((await self.post("/api/login", login)).status, 401)
        self.assertEqual((await self.post("/api/login", login | {"password": new})).status, 200)
        self.assertEqual(await (await self.client.get(url)).json(), before)

    async def test_approver_changes_only_own_password(self):
        await self.login("teacher")
        new = self.f.secret + "-teacher"
        data = {"current": self.f.secret, "new": new, "confirm": new, "login": "office"}
        self.assertEqual((await self.post("/api/account/password", data)).status, 200)
        await self.login("office")
        result = await self.post("/api/login", {"role": "staff", "login": "teacher", "password": new})
        self.assertEqual(result.status, 200)

    async def test_core_password_change_uses_bound_staff_identity(self):
        await self.login("teacher")
        with database(True) as con:
            con.execute("UPDATE users SET auth_subject='bound' WHERE login='teacher'")
        new = self.f.secret + "-core"
        data = {"current": self.f.secret, "new": new, "confirm": new}
        with patch.object(identity, "demo", return_value=False), patch.object(
            identity.core, "sign_in", return_value=("token", "bound")
        ), patch.object(identity.core, "post") as update:
            self.assertEqual((await self.post("/api/account/password", data)).status, 200)
        update.assert_called_once_with("/auth/v1/user", {"password": new, "current_password": self.f.secret}, "token", method="PUT")

    async def test_polling_does_not_extend_kiosk_session(self):
        await self.login("2601")
        with database(True) as con:
            con.execute("UPDATE sessions SET touched=?", (now() - 119,))
        self.assertEqual((await self.client.get("/api/docs")).status, 200)
        with patch.object(identity, "now", return_value=now() + 2):
            self.assertEqual((await self.client.get("/api/docs")).status, 401)

    async def test_receipt_retry_uses_first_revision_and_form_name(self):
        await self.login("2601")
        upload = {
            "nonce": "retry",
            "filename": "Computer Lab.pdf",
            "file": base64.b64encode(self.f.pdf()).decode(),
        }
        first = await (await self.post("/api/docs", upload)).json()
        path = "/api/docs/" + str(first["id"])
        await self.login("teacher")
        d = await (await self.client.get(path)).json()
        result = await self.post(
            path + "/decision",
            {"stamp": d["stamp"], "action": "revise", "reason": "시간 수정"},
        )
        self.assertEqual(result.status, 200)
        await self.login("2601")
        d = await (await self.client.get(path)).json()
        changed = base64.b64encode(self.f.pdf(title="Computer Lab afternoon")).decode()
        result = await self.post(
            path + "/revision",
            {"stamp": d["stamp"], "filename": upload["filename"], "file": changed},
        )
        self.assertEqual(result.status, 200)
        for edits in ({"file": changed}, {"filename": "다른 양식.pdf"}):
            self.assertEqual((await self.post("/api/docs", upload | edits)).status, 409)
        replay = await self.post("/api/docs", upload)
        self.assertEqual(replay.status, 201)
        self.assertEqual(await replay.json(), first)
        listing = await (await self.client.get("/api/docs")).json()
        self.assertEqual((listing["total"], listing["items"][0]["rev"]), (1, 2))

    async def test_admin_can_classify_authenticated_student_during_roster_outage(self):
        upload = {
            "nonce": "unknown-form",
            "filename": "Scan.pdf",
            "file": base64.b64encode(self.f.pdf(title="Other form")).decode(),
        }
        await self.login("2601")
        student_doc = await (await self.post("/api/docs", upload)).json()
        await self.login("office")
        with patch.object(
            identity, "lookup", side_effect=Issue("명부 조회 지연", 503)
        ) as lookup:
            staff_doc = await (await self.post("/api/docs", upload)).json()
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

    async def test_csrf_login_throttle_and_bad_file(self):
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
