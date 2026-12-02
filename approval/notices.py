"""School inbox, Web Push delivery and Korean school-hour reminder rules."""

import base64
import binascii
from collections import defaultdict
from datetime import datetime, timedelta, timezone
import json
import os
from urllib.parse import urlsplit

from .db import Issue, database, now, record, required, rows

KST = timezone(timedelta(hours=9))
PUSH_HOSTS = {"fcm.googleapis.com", "updates.push.services.mozilla.com", "push.services.mozilla.com"}
PUSH_DOMAINS = ("push.apple.com", "notify.windows.com")


def hours_open(t):
    return 8 <= datetime.fromtimestamp(t, KST).hour < 22


def interval(kind, t):
    weekend = datetime.fromtimestamp(t, KST).weekday() >= 5
    return 3600 * (3 if kind == "principal" else 5 if weekend else 2)


def _staff(user):
    if user["role"] not in ("admin", "staff"):
        raise Issue("교직원 권한이 필요합니다.", 403)


def _enabled():
    return all(os.getenv(name) for name in
               ("DICS_VAPID_PUBLIC_KEY", "DICS_VAPID_PRIVATE_KEY", "DICS_VAPID_SUBJECT"))


def inbox(user):
    _staff(user)
    with database() as con:
        params = (user["id"],)
        result = {
            "public_key": os.getenv("DICS_VAPID_PUBLIC_KEY") if _enabled() else "",
            "items": rows(con, """SELECT id,doc,title,body,kind,created,read_at FROM notices
                        WHERE uid=? AND visible=1 ORDER BY read_at IS NULL DESC, id DESC LIMIT 100""", params),
            "unread": con.execute("SELECT count(*) FROM notices WHERE uid=? AND visible=1 AND read_at IS NULL",
                                  params).fetchone()[0],
        }
        if user["role"] == "admin":
            history = rows(con, """SELECT a.at,u.label actor,a.detail FROM admin_log a JOIN users u ON u.id=a.actor
                            WHERE a.action='manual_notice' ORDER BY a.id DESC LIMIT 100""")
            result["history"] = [{**json.loads(row["detail"]), "at":row["at"], "actor":row["actor"]}
                                 for row in history]
        return result


def _endpoint(value):
    endpoint = required(value, "푸시 서비스 주소", 3000)
    try:
        url = urlsplit(endpoint)
        host = url.hostname or ""
        valid = (url.scheme == "https" and url.port in (None, 443) and not url.username
                 and not url.password and not url.fragment and url.path.startswith("/")
                 and (host in PUSH_HOSTS or any(host == d or host.endswith("." + d) for d in PUSH_DOMAINS)))
    except ValueError:
        valid = False
    if not valid:
        raise Issue("이 브라우저의 푸시 알림 서비스 주소를 확인해 주세요.")
    return endpoint


def _key(value, length):
    value = required(value, "푸시 구독 키", 120)
    try:
        raw = base64.b64decode(value + "=" * (-len(value) % 4), altchars=b"-_", validate=True)
        if len(raw) != length:
            raise ValueError()
        if length == 65:
            from cryptography.hazmat.primitives.asymmetric import ec
            ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), raw)
    except (ValueError, binascii.Error):
        raise Issue("브라우저의 푸시 구독 키가 잘못되었습니다.")
    return value


def update(user, data):
    _staff(user)
    uid, op = user["id"], data.get("op")
    with database(True) as con:
        if op in ("open", "read"):
            notice = data.get("id")
            if type(notice) is not int:
                raise Issue("알림을 선택해 주세요.")
            con.execute("UPDATE notices SET read_at=COALESCE(read_at,?) WHERE id=? AND uid=?", (now(), notice, uid))
            if op == "open":
                row = con.execute(
                    "SELECT id,doc,title,body,created,kind,read_at FROM notices WHERE id=? AND uid=?",
                    (notice, uid),
                ).fetchone()
                if not row:
                    raise Issue("알림을 찾을 수 없습니다.", 404)
                return dict(row)
        elif op == "unsubscribe":
            con.execute("DELETE FROM push_subscriptions WHERE uid=? AND endpoint=?", (uid, _endpoint(data.get("endpoint"))))
        elif op == "subscribe":
            if not _enabled():
                raise Issue("학교 휴대폰 알림 연결 설정이 필요합니다.", 503)
            subscription = data.get("subscription")
            if not isinstance(subscription, dict) or not isinstance(subscription.get("keys"), dict):
                raise Issue("브라우저의 푸시 구독 정보가 필요합니다.")
            endpoint = _endpoint(subscription.get("endpoint"))
            key = _key(subscription["keys"].get("p256dh"), 65)
            auth = _key(subscription["keys"].get("auth"), 16)
            previous = con.execute("SELECT id,uid FROM push_subscriptions WHERE endpoint=?", (endpoint,)).fetchone()
            if previous and previous["uid"] != uid:
                raise Issue("이 기기의 기존 구독을 해제하고 다시 등록해 주세요.", 409)
            con.execute("""INSERT INTO push_subscriptions(uid,endpoint,p256dh,auth) VALUES(?,?,?,?)
                        ON CONFLICT(endpoint) DO UPDATE SET p256dh=excluded.p256dh,auth=excluded.auth""",
                        (uid,endpoint,key,auth))
        else:
            raise Issue("알림 작업을 확인해 주세요.")
    return {"ok": True}


def _insert(con, uid, title, body, kind, t, doc=None, push=True, visible=True, quiet_override=False):
    notice = con.execute(
        """INSERT INTO notices(uid,doc,title,body,kind,created,push,visible,quiet_override)
           VALUES(?,?,?,?,?,?,?,?,?)""", (uid,doc,title,body,kind,t,push,visible,quiet_override),
    ).lastrowid
    if push:
        con.execute("INSERT INTO push_delivery(notice,subscription,due) SELECT ?,id,? FROM push_subscriptions WHERE uid=?",
                    (notice, t, uid))
    return notice


def _recipients(con, target, selected, pending):
    members = {r[0] for r in con.execute("SELECT id FROM users WHERE role='staff' AND active=1")}
    if target == "person":
        if type(selected) is not int or selected not in members:
            raise Issue("활성 교직원 계정을 선택해 주세요.")
        members = {selected}
    elif target in ("manager", "principal", "subject"):
        row = con.execute("SELECT config FROM school_directory WHERE id=1").fetchone()
        cfg = json.loads(row[0]) if row else {}
        if target == "subject":
            members &= {uid for room in cfg.get("classes", {}).values() for uid in room.values()}
        else:
            members &= {cfg.get(target)}
    elif target != "all":
        raise Issue("수신 대상을 확인해 주세요.")
    if pending:
        members &= {r[0] for r in con.execute("""SELECT DISTINCT t.uid FROM approval_tasks t JOIN docs d ON d.id=t.doc
                  WHERE t.state='pending' AND d.status='pending' AND (? IN ('all','person') OR t.kind=?)""",
                                              (target,target))}
    return sorted(members)


def manual(user, data, clock=now):
    if user["role"] != "admin":
        raise Issue("관리자 권한이 필요합니다.", 403)
    title = required(data.get("title"), "알림 제목", 100)
    body = required(data.get("body"), "알림 내용", 1500)
    in_app, push = data.get("in_app", True), data.get("push", True)
    if type(in_app) is not bool or type(push) is not bool or not (in_app or push):
        raise Issue("발송 경로를 선택해 주세요.")
    t = clock()
    outside = not hours_open(t)
    if outside and data.get("confirmed") is not True:
        return {"confirmation": True}
    with database(True) as con:
        target = data.get("target", "all")
        selected = _recipients(con, target, data.get("uid"), data.get("pending_only") is True)
        if not selected:
            raise Issue("조건에 맞는 선생님이 없습니다.")
        for uid in selected:
            _insert(con, uid, title, body, "manual", t, push=push, visible=in_app, quiet_override=outside)
        record(con, user["id"], "manual_notice", {"recipients": selected, "target":target,
               "title":title, "body":body, "in_app":in_app, "push":push, "quiet_override":outside})
    return {"count": len(selected)}


# The most recent assignment identifies a particular review round even when a
# teacher is reassigned or a reset happens twice within the same second.
ACTIVE = """FROM approval_tasks t JOIN docs d ON d.id=t.doc JOIN users u ON u.id=t.uid
    JOIN outbox o ON o.id=(SELECT max(z.id) FROM outbox z WHERE z.doc=t.doc AND z.step=t.id
        AND z.uid=t.uid AND z.kind LIKE 'assigned%')
    WHERE t.state='pending' AND d.status='pending' AND u.active=1"""


def schedule(t):
    if not hours_open(t):
        return
    with database(True) as con:
        tasks = rows(con, """SELECT t.id,t.uid,t.kind,t.doc,t.started,t.notified,
                             o.id assignment,d.code """ + ACTIVE + " AND t.started<=?", (t,))
        assignments = defaultdict(list)
        pending = defaultdict(list)
        due_intervals = defaultdict(set)
        for task in tasks:
            uid = task["uid"]
            pending[uid].append(task)
            cadence = interval(task["kind"], t)
            if task["notified"] is None:
                assignments[(uid, task["doc"])].append(task)
            elif t - task["notified"] >= cadence:
                due_intervals[uid].add(cadence)

        for (uid, doc), group in assignments.items():
            body = "접수번호 " + group[0]["code"] + " 기안서를 확인해 주세요."
            notice = _insert(con, uid, "새로운 결재 요청", body, "assigned", t, doc=doc)
            _link_tasks(con, notice, group)
            con.executemany("UPDATE approval_tasks SET notified=? WHERE id=?", [(t,task["id"]) for task in group])
            con.executemany("UPDATE outbox SET state='sent',lease=NULL WHERE id=?",
                            [(task["assignment"],) for task in group])

        for uid, cadences in due_intervals.items():
            group = pending[uid]
            count = len({task["doc"] for task in group})
            notice = _insert(con, uid, "미결재 기안서", f"결재를 기다리는 기안서가 {count}건 있습니다.", "reminder", t)
            _link_tasks(con, notice, group)
            # Staggered assignments in the same reminder interval share one digest.
            con.executemany("UPDATE approval_tasks SET notified=? WHERE id=?",
                            [(t, task["id"]) for task in group if interval(task["kind"], t) in cadences])


def _link_tasks(con, notice, group):
    con.executemany("INSERT INTO notice_tasks(notice,task,assignment) VALUES(?,?,?)",
                    [(notice, task["id"], task["assignment"]) for task in group])


def _still_pending(con, notice):
    return con.execute("SELECT 1 " + ACTIVE + """ AND EXISTS (
        SELECT 1 FROM notice_tasks n WHERE n.notice=? AND n.task=t.id AND n.assignment=o.id) LIMIT 1""",
                       (notice,)).fetchone() is not None


def cancel_pending(con, doc_id, task_id):
    # Historical notice metadata and task links remain available for auditing.
    condition = "t.doc=?" if task_id is None else "t.doc=? AND t.id=?"
    params = (doc_id,) if task_id is None else (doc_id,task_id)
    affected = con.execute("SELECT DISTINCT n.notice FROM notice_tasks n JOIN approval_tasks t "
                           "ON t.id=n.task WHERE " + condition, params).fetchall()
    for row in affected:
        others = con.execute("SELECT 1 " + ACTIVE + " AND NOT (" + condition + """)
                AND EXISTS (SELECT 1 FROM notice_tasks n WHERE n.notice=? AND n.task=t.id
                            AND n.assignment=o.id) LIMIT 1""", (*params,row[0])).fetchone()
        if not others:
            con.execute("UPDATE push_delivery SET state='cancelled' WHERE notice=? AND state='queued'", (row[0],))


def _claim(t):
    with database(True) as con:
        while True:
            row = con.execute("""SELECT p.*,s.endpoint,s.p256dh,s.auth,n.kind,n.quiet_override,n.doc
                FROM push_delivery p JOIN notices n ON n.id=p.notice JOIN push_subscriptions s ON s.id=p.subscription
                JOIN users u ON u.id=s.uid AND u.id=n.uid AND u.active=1
                WHERE p.state IN ('queued','sending') AND p.due<=? AND (? OR n.quiet_override=1)
                ORDER BY p.due,p.notice,p.subscription LIMIT 1""", (t,hours_open(t))).fetchone()
            if not row:
                return None
            pair = (row["notice"],row["subscription"])
            if row["kind"] != "manual" and not _still_pending(con, row["notice"]):
                con.execute("UPDATE push_delivery SET state='cancelled' WHERE notice=? AND subscription=?",pair)
                continue
            con.execute("""UPDATE push_delivery SET state='sending',attempts=attempts+1,due=?
                WHERE notice=? AND subscription=?""", (t+60, *pair))
            return dict(row, attempts=row["attempts"]+1)


def _send(job):
    import requests
    from pywebpush import webpush, WebPushException

    class PushSession(requests.Session):
        def request(self, *args, **kwargs):
            kwargs["allow_redirects"] = False
            return super().request(*args, **kwargs)

    endpoint = _endpoint(job["endpoint"])
    payload = {k:job[k] for k in ("notice","doc","kind")}
    with PushSession() as session:
        try:
            response = webpush(
                subscription_info={"endpoint": endpoint, "keys":{"auth":job["auth"],"p256dh":job["p256dh"]}},
                data=json.dumps(payload), vapid_private_key=os.environ["DICS_VAPID_PRIVATE_KEY"],
                vapid_claims={"sub":os.environ["DICS_VAPID_SUBJECT"]}, requests_session=session,
                ttl=300, timeout=8,
            )
            return response.status_code
        except WebPushException as exc:
            if exc.response is not None:
                return exc.response.status_code
            raise


def flush(clock=now, send=_send):
    for _ in range(30):
        t = clock()
        job = _claim(t)
        if not job:
            return
        try:
            response = send(job)
        except Exception:
            response = 503
        with database(True) as con:
            if response in (404,410):
                con.execute("DELETE FROM push_subscriptions WHERE id=? AND endpoint=?",
                            (job["subscription"], job["endpoint"]))
                continue
            success = 200 <= response < 300
            state = "sent" if success else "failed" if job["attempts"] >= 8 else "queued"
            con.execute("""UPDATE push_delivery SET state=?,due=? WHERE notice=? AND subscription=?
                         AND state='sending' AND attempts=?""",
                        (state,clock()+min(3600,30*2**job["attempts"]),job["notice"],job["subscription"],job["attempts"]))
