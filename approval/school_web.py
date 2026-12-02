"""School approval HTTP endpoints. All mutations use the application's origin middleware."""

import asyncio
import secrets
import os
from functools import partial

from aiohttp import web

from . import admin, google_login, identity, reports, notices, school_admin, school_roster, school_intake, scans
from .db import Issue, database, now, record


def register(application):
    from .web import LOCK, ORIGIN, page_number, payload, pdf_job, user

    def kiosk(req):
        token = req.cookies.get("dics_lobby")
        if token:
            with database() as con:
                row = con.execute("""SELECT u.id,u.role,u.login,u.label,u.core_student_id FROM lobby_devices k
                    JOIN users u ON u.id=k.creator WHERE k.token=? AND u.active=1 AND u.role='admin'""",
                                  (identity.digest(token),)).fetchone()
            if row:
                return dict(row)
        return None

    async def config(req):
        return web.json_response({"demo": identity.demo(), "google": google_login.configured(),
                                  "push_key": os.getenv("DICS_VAPID_PUBLIC_KEY",""), "kiosk": bool(kiosk(req))})

    async def google(req):
        origin = req.app[ORIGIN]
        secure = origin.startswith("https:")
        if req.match_info["op"] == "start":
            state, url = google_login.start(req.query.get("role"), origin)
            resp = web.Response(status=302, headers={"Location": url})
            resp.set_cookie("dics_google", state, path="/api/google", max_age=600,
                            httponly=True, secure=secure, samesite="Lax")
            return resp
        token = await asyncio.to_thread(google_login.finish, req.query.get("state"),
                    req.cookies.get("dics_google"), req.query.get("code"), origin)
        resp = web.Response(status=303, headers={"Location": "/?view=staff"})
        resp.del_cookie("dics_google", path="/api/google")
        resp.set_cookie("dics_session", token, path="/", httponly=True, secure=secure, samesite="Strict")
        return resp

    async def pair(req):
        u = user(req)
        admin.ensure(u)
        data = await payload(req)
        if type(data.get("enabled")) is not bool:
            raise Issue("로비 기기 등록 여부를 확인해 주세요.")
        token = secrets.token_urlsafe(32)
        with database(True) as con:
            con.execute("DELETE FROM lobby_devices WHERE token=?", (identity.digest(req.cookies.get("dics_lobby","")),))
            if data["enabled"]:
                con.execute("INSERT INTO lobby_devices VALUES(?,?,?)", (identity.digest(token), u["id"], now()))
            record(con, u["id"], "lobby_device", {"enabled": data["enabled"]})
        resp = web.json_response({"ok": True})
        if data["enabled"]:
            resp.set_cookie("dics_lobby", token, path="/", httponly=True, secure=req.app[ORIGIN].startswith("https:"),
                            max_age=365*86400, samesite="Strict")
        else:
            resp.del_cookie("dics_lobby", path="/")
        return resp

    async def kiosk_scan(req):
        u = kiosk(req)
        if not u:
            raise Issue("관리자가 등록한 로비 기기에서 스캔해 주세요.", 403)
        if req.method == "GET":
            body = await pdf_job(req, school_intake.template, u)
            return web.Response(body=body,content_type="application/pdf")
        async with req.app[LOCK]:
            data = await payload(req)
            doc = await pdf_job(req, partial(school_intake.submit, allow_queue=True, manual_review=data.get("review") is True),
                                u, data.get("nonce"), scans.upload(data), data.get("filename"))
        if doc.get("verification"):
            return web.json_response({"verification": doc["verification"]}, status=202)
        return web.json_response({"code":doc["code"]}, status=201)

    async def change_doc(req):
        u = user(req)
        await asyncio.to_thread(school_admin.review, u, int(req.match_info["id"]), await payload(req))
        return web.json_response({"ok":True})

    async def archive(req):
        from . import queries
        u = user(req)
        admin.ensure(u)
        body, code = await pdf_job(req, queries.final_file, u, int(req.match_info["id"]), True)
        return web.Response(body=body, content_type="application/pdf",
                            headers={"Content-Disposition": f'attachment; filename="archive-{code}.pdf"'})

    async def management(req):
        u = user(req)
        admin.ensure(u)
        op = req.match_info["op"]
        if req.method == "GET":
            if op == "reports":
                return web.json_response(await asyncio.to_thread(reports.summary, u, dict(req.query)))
            data = await asyncio.to_thread(reports.workbook, u, dict(req.query))
            return web.Response(body=data, content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                                headers={"Content-Disposition": 'attachment; filename="approval.xlsx"'})
        action = {"assignment":school_roster.assign_teacher, "account":admin.change_staff, "notice":notices.manual}[op]
        result = await asyncio.to_thread(action, u, await payload(req))
        return web.json_response(result if isinstance(result,dict) else {"ok":True})

    async def queue(req):
        u = user(req)
        admin.ensure(u)
        key = int(req.match_info["id"])
        if req.method == "POST":
            result = await pdf_job(req, school_intake.review_scan, u, key, await payload(req))
        elif req.path.endswith(".png"):
            body = await pdf_job(req, school_intake.review_page, u, key, page_number(req))
            return web.Response(body=body, content_type="image/png")
        else:
            result = await pdf_job(req, school_intake.review_info, u, key)
        return web.json_response(result)

    async def inbox(req):
        u = user(req)
        if u["role"] not in ("staff","admin"):
            raise Issue("교직원 계정으로 로그인해 주세요.",403)
        if req.method == "GET":
            data = await asyncio.to_thread(notices.inbox, u)
        else:
            data = await asyncio.to_thread(notices.update, u, await payload(req))
        return web.json_response(data if data is not None else {"ok":True})

    application.add_routes([
        web.get("/api/config", config), web.get("/api/google/{op:start|callback}", google),
        web.post("/api/admin/kiosk",pair), web.post("/api/kiosk/scan",kiosk_scan),
        web.get("/api/kiosk/form.pdf",kiosk_scan), web.get("/api/notices",inbox), web.post("/api/notices",inbox),
        web.get(r"/api/docs/{id:\d+}/archive.pdf",archive), web.post(r"/api/docs/{id:\d+}/manage",change_doc),
        web.get(r"/api/admin/queue/{id:\d+}",queue), web.post(r"/api/admin/queue/{id:\d+}",queue),
        web.get(r"/api/admin/queue/{id:\d+}/page.png",queue),
        web.get("/api/admin/{op:reports|report[.]xlsx}",management),
        web.post("/api/admin/{op:assignment|account|notice}",management),
    ])
