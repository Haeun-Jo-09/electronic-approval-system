import os
import secrets
import smtplib
import ssl
from email.message import EmailMessage
from urllib.parse import urlsplit

from . import notices
from .db import database, now
from .flow import delegation, queue


def schedule(t):
    notices.schedule(t)
    with database(True) as con:
        assignments = con.execute(
            """SELECT d.id,d.since,s.uid FROM docs d JOIN steps s ON s.doc=d.id AND s.seq=d.step
            WHERE d.status='pending'"""
        ).fetchall()
        for d in assignments:
            users = [d["uid"]]
            if os.getenv("DICS_DELEGATION") == "1":
                users += [
                    g[0]
                    for g in con.execute(
                        "SELECT deputy FROM delegates WHERE principal=? AND starts<=? AND ends>? AND revoked IS NULL",
                        (d["uid"], t, t),
                    )
                ]
            for uid in users:
                queue(con, d["id"], "assigned", uid)
                if t - d["since"] >= 7200:
                    queue(con, d["id"], "reminder", uid)


def claim(t):
    with database(True) as con:
        while True:
            job = con.execute(
                """SELECT o.*,u.email,d.code,d.rev current_rev,d.step current_step,d.status,s.uid principal
                FROM outbox o JOIN docs d ON d.id=o.doc JOIN users u ON u.id=o.uid
                LEFT JOIN steps s ON s.doc=d.id AND s.seq=o.step
                LEFT JOIN approval_tasks task ON task.doc=o.doc AND task.id=o.step
                WHERE task.id IS NULL AND o.state IN ('queued','sending') AND o.due<=? ORDER BY o.due,o.id LIMIT 1""",
                (t,),
            ).fetchone()
            if not job:
                return None
            assigned = job["step"] == job["current_step"] and (
                job["uid"] == job["principal"] or delegation(con, job["principal"], job["uid"], t)
            )
            valid = (
                assigned
                and job["status"] == "pending"
                and job["rev"] == job["current_rev"]
            )
            if not valid:
                con.execute(
                    "UPDATE outbox SET state='cancelled' WHERE id=?", (job["id"],)
                )
                continue
            lease = secrets.token_hex(16)
            con.execute(
                "UPDATE outbox SET state='sending',lease=?,due=? WHERE id=?",
                (lease, t + 120, job["id"]),
            )
            return dict(job, lease=lease)


def deliver(job):
    host = os.getenv("SMTP_HOST", "")
    sender = os.getenv("SMTP_FROM", "")
    origin = os.getenv("APP_ORIGIN", "")
    if not host or not sender or not job["email"] or urlsplit(origin).scheme != "https":
        raise RuntimeError("메일 또는 HTTPS 서비스 주소 설정 필요")
    msg = EmailMessage()
    msg["From"] = sender
    msg["To"] = job["email"]
    msg["Subject"] = (
        "[DICS] 결재 대기 2시간 경과"
        if job["kind"] == "reminder"
        else "[DICS] 검토할 기안서가 있습니다"
    )
    msg["Message-ID"] = (
        f'<approval-{job["code"]}-{job["rev"]}-{job["step"]}-{job["uid"]}-{job["kind"]}@{sender.rpartition("@")[2]}>'
    )
    msg.set_content(
        "교직원 결재함에서 로그인 후 확인해 주세요.\n"
        + origin.rstrip("/")
        + "/?view=staff"
    )
    with smtplib.SMTP(host, int(os.getenv("SMTP_PORT", "587")), timeout=12) as smtp:
        smtp.starttls(context=ssl.create_default_context())
        if os.getenv("SMTP_USER"):
            smtp.login(os.environ["SMTP_USER"], os.environ["SMTP_PASSWORD"])
        smtp.send_message(msg)


def tick(send=deliver, clock=now):
    schedule(clock())
    notices.flush(clock)
    for _ in range(40):
        job = claim(clock())
        if not job:
            break
        try:
            send(job)
            state, error = "sent", ""
        except Exception as exc:
            state = "failed" if job["attempts"] + 1 >= 8 else "queued"
            error = "메일 연결 설정 또는 수신 주소 확인 (" + type(exc).__name__ + ")"
        with database(True) as con:
            con.execute(
                """UPDATE outbox SET state=?,error=?,attempts=attempts+1,due=?,lease=NULL
                           WHERE id=? AND state='sending' AND lease=?""",
                (
                    state,
                    error,
                    clock() + min(3600, 60 * 2 ** min(job["attempts"], 6)),
                    job["id"],
                    job["lease"],
                ),
            )
