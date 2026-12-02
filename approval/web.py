import asyncio
import contextlib
import multiprocessing
from functools import partial
from concurrent.futures import ProcessPoolExecutor
import json
import logging
import os
from pathlib import Path
from urllib.parse import urlsplit

from aiohttp import web

from . import admin, flow, identity, notifications, queries, scans, school_intake, subjects
from .db import Issue, database, initialize, record

STATIC = Path(__file__).with_name("static")
LOG = logging.getLogger(__name__)
LOCK = web.AppKey("scan_slots", asyncio.Semaphore)
POOL = web.AppKey("pdf_pool", ProcessPoolExecutor)
ORIGIN = web.AppKey("origin", str)


@web.middleware
async def boundary(req, handler):
    try:
        if req.method == "POST":
            if (
                req.headers.get("Origin") != req.app[ORIGIN]
                or req.content_type != "application/json"
            ):
                raise Issue("같은 서비스 화면에서 다시 요청해 주세요.", 403)
        response = await handler(req)
    except Issue as exc:
        response = web.json_response({"error": str(exc)}, status=exc.status)
    except web.HTTPException as exc:
        response = web.json_response(
            {"error": "요청 주소나 용량을 확인해 주세요."}, status=exc.status
        )
    except Exception:
        LOG.exception("request failed")
        response = web.json_response(
            {"error": "처리 중 오류가 발생했습니다."}, status=500
        )
    response.headers.update(
        {
            "Cache-Control": "no-store",
            "Referrer-Policy": "no-referrer",
            "X-Content-Type-Options": "nosniff",
            "X-Frame-Options": "DENY",
            "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
            "Content-Security-Policy": "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'; connect-src 'self' http://127.0.0.1:17653",
        }
    )
    return response


def page_number(req):
    try:
        return min(1_000_000, max(0, int(req.query.get("page", 0))))
    except ValueError:
        raise Issue("페이지 번호를 확인해 주세요.")


async def payload(req):
    try:
        data = await req.json()
        if isinstance(data, dict):
            return data
    except (ValueError, UnicodeError):
        pass
    raise Issue("요청 형식을 확인해 주세요.")


def user(req, touch=False):
    return identity.session(req.cookies.get("dics_session"), touch)


async def auth(req):
    data = await payload(req)
    token = await asyncio.to_thread(
        identity.authenticate,
        data.get("role"),
        data.get("login"),
        data.get("password"),
        req.remote or "unknown",
    )
    old = req.cookies.get("dics_session")
    if old:
        with database(True) as con:
            con.execute("DELETE FROM sessions WHERE token=?", (identity.digest(old),))
    resp = web.json_response({"ok": True})
    resp.set_cookie(
        "dics_session",
        token,
        httponly=True,
        secure=req.app[ORIGIN].startswith("https://"),
        samesite="Strict",
        path="/",
    )
    return resp


async def logout(req):
    with database(True) as con:
        con.execute(
            "DELETE FROM sessions WHERE token=?",
            (identity.digest(req.cookies.get("dics_session", "")),),
        )
    r = web.json_response({"ok": True})
    r.del_cookie("dics_session", path="/")
    return r


async def me(req):
    u = user(req, touch=req.method == "POST")
    return web.json_response({k: u[k] for k in ("id", "role", "label")})


async def public(req):
    return web.json_response(
        queries.board(
            req.query.get("q", "")[:80], req.query.get("status", ""), page_number(req)
        )
    )


async def pdf_job(req, function, *args):
    return await asyncio.get_running_loop().run_in_executor(
        req.app[POOL], function, *args
    )


async def pool_context(app):
    with ProcessPoolExecutor(
        max_workers=2, mp_context=multiprocessing.get_context("spawn")
    ) as pool:
        app[POOL] = pool
        yield


async def docs(req):
    u = user(req)
    if req.method == "GET":
        return web.json_response(
            queries.list_docs(
                u,
                req.query.get("q", "")[:160],
                req.query.get("status", ""),
                page_number(req),
                dict(req.query),
            )
        )
    if u["role"] not in ("admin", "student"):
        raise Issue("접수 권한이 없습니다.", 403)
    async with req.app[LOCK]:
        data = await payload(req)
        raw = scans.upload(data)
        d = await pdf_job(
            req, partial(school_intake.submit, allow_queue=True, manual_review=data.get("review") is True), u, data.get("nonce"), raw, data.get("filename"),
            req.cookies.get("dics_session"),
        )
    if d.get("verification"):
        return web.json_response(d, status=202)
    return web.json_response({"id": d["id"], "code": d["code"]}, status=201)


async def school_form(req):
    u = user(req)
    if u["role"] not in ("admin", "student"):
        raise Issue("학생 또는 접수 담당자만 양식을 받을 수 있습니다.", 403)
    body = await pdf_job(req, school_intake.template, u)
    return web.Response(
        body=body,
        content_type="application/pdf",
        headers={"Content-Disposition": 'attachment; filename="DICS-school-form.pdf"'},
    )


def document_page(u, doc_id, stamp, page):
    body, _ = queries.file_data(u, doc_id, stamp)
    return scans.page_image(body, page)


async def document(req):
    u = user(req)
    doc_id = int(req.match_info["id"])
    action = req.match_info.get("action", "")
    if req.method == "GET":
        if not action:
            return web.json_response(queries.detail(u, doc_id))
        if action == "print.pdf":
            body, code = await pdf_job(req, queries.final_file, u, doc_id)
            return web.Response(
                body=body,
                content_type="application/pdf",
                headers={"Content-Disposition": f'inline; filename="{code}.pdf"'},
            )
        if action == "page.png":
            try:
                stamp = int(req.query.get("v", "0"))
            except ValueError:
                raise Issue("개정 번호를 확인해 주세요.")
            image = await pdf_job(req, document_page, u, doc_id, stamp, page_number(req))
            return web.Response(body=image, content_type="image/png")
    if req.method == "POST":
        if action == "revision":
            async with req.app[LOCK]:
                data = await payload(req)
                current, _ = queries.file_data(
                    u, doc_id, data.get("stamp"), editing=True
                )
                if "marks" in data:
                    body = await pdf_job(req, scans.annotate, current, data["marks"])
                    method = "markup"
                else:
                    body, _, _, nums = await pdf_job(
                        req, scans.scan, scans.upload(data), data.get("filename")
                    )
                    if nums and nums != [u.get("login")]:
                        raise Issue(
                            "수정본의 학번이 로그인한 학생과 일치하지 않습니다."
                        )
                    method = "replacement"
                flow.revised(user(req), doc_id, data, body, method)
        elif action == "decision":
            data = await payload(req)
            with database() as con:
                school = flow.is_school(con, doc_id)
            if school:
                result = await asyncio.to_thread(subjects.act, u, doc_id, data)
                return web.json_response(result)
            flow.decide(u, doc_id, data)
        elif action == "route":
            await asyncio.to_thread(flow.manual, u, doc_id, await payload(req))
        else:
            raise web.HTTPNotFound()
        return web.json_response({"ok": True})
    raise web.HTTPNotFound()


async def manage(req):
    u = user(req)
    admin.ensure(u)
    if req.method == "GET":
        return web.json_response(admin.overview(u))
    data = await payload(req)
    op = req.match_info["op"]
    if op == "retry":
        with database(True) as con:
            changed = con.execute(
                "UPDATE outbox SET state='queued',attempts=0,due=0,error='' WHERE id=? AND state='failed'",
                (data.get("id"),),
            ).rowcount
            if not changed:
                raise Issue("재시도할 실패 건이 없습니다.")
            record(con, u["id"], "retry", {"id": data.get("id")})
    else:
        func = {
            "staff": admin.add_staff,
            "routes": admin.save_route,
            "delegates": admin.grant,
        }.get(op)
        if not func:
            raise web.HTTPNotFound()
        await asyncio.to_thread(func, u, data)
    return web.json_response({"ok": True})


async def static(req):
    filename = req.match_info.get("file") or ("index.html" if req.path == "/" else req.path.lstrip("/"))
    if filename not in ("index.html", "ui.js", "work.js", "subject-work.js", "style.css", "mark.svg", "push.js", "reports.js", "admin-work.js",
                        "manifest.webmanifest", "sw.js", "pwa-192.png", "pwa-512.png"):
        raise web.HTTPNotFound()
    return web.FileResponse(STATIC / filename)


async def worker_context(app):
    from . import backups

    async def run(task):
        while True:
            try:
                await asyncio.to_thread(task)
            except Exception:
                LOG.exception("Worker failed: %s", task.__name__)
            await asyncio.sleep(30)

    job = asyncio.gather(*(run(task) for task in (notifications.tick, school_intake.retry_due, backups.daily)))
    yield
    job.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await job


def app(origin=None, worker=True):
    origin = (origin or os.getenv("APP_ORIGIN", "http://127.0.0.1:8080")).rstrip("/")
    url = urlsplit(origin)
    loopback = url.hostname in ("localhost", "127.0.0.1", "::1")
    if (
        url.path
        or url.query
        or url.fragment
        or url.username
        or not url.hostname
        or url.scheme not in ("http", "https")
        or (url.scheme != "https" and not loopback)
    ):
        raise RuntimeError("운영 APP_ORIGIN은 HTTPS 서비스 원점을 지정하세요.")
    if identity.demo() and not loopback:
        raise RuntimeError("데모 계정은 로컬 주소에서만 사용하세요.")
    initialize()
    application = web.Application(
        middlewares=[boundary], client_max_size=17 * 1024 * 1024
    )
    application[ORIGIN] = origin
    application[LOCK] = asyncio.Semaphore(2)
    routes = [
        web.get("/", static),
        web.get("/sw.js", static),
        web.get("/manifest.webmanifest", static),
        web.get("/assets/{file}", static),
        web.get("/api/board", public),
        web.get("/api/school/form.pdf", school_form),
        web.post("/api/login", auth),
        web.post("/api/logout", logout),
        web.get("/api/me", me),
        web.post("/api/activity", me),
        web.get("/api/docs", docs),
        web.post("/api/docs", docs),
        web.get(r"/api/docs/{id:\d+}", document),
        web.get(r"/api/docs/{id:\d+}/{action}", document),
        web.post(r"/api/docs/{id:\d+}/{action}", document),
        web.get("/api/admin", manage),
        web.post("/api/admin/{op}", manage),
    ]
    from . import school_web
    school_web.register(application)
    application.add_routes(routes)
    application.cleanup_ctx.append(pool_context)
    if worker:
        application.cleanup_ctx.append(worker_context)
    return application
