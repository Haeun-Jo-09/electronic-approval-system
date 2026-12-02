"""School-specific notification scheduling, delivery and access controls."""
import base64
from datetime import datetime
from unittest import TestCase
from unittest.mock import patch

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec

from approval import notices, subjects
from approval.db import Issue, database
from tests.support import Fixture


def at(day, hour):
    return int(datetime(2026, 12, day, hour, tzinfo=notices.KST).timestamp())


class Notices(TestCase):
    def setUp(self):
        self.fx = Fixture()
        self.addCleanup(self.fx.close)
        self.teacher = self.fx.users["teacher"]
        self.admin = self.fx.users["office"]
        self.student = self.fx.users["2601"]
        self.fx.school()
        env = patch.dict("os.environ", {"DICS_VAPID_PRIVATE_KEY":"private", "DICS_VAPID_PUBLIC_KEY":"public",
                                        "DICS_VAPID_SUBJECT":"mailto:example@example.invalid"})
        env.start()
        self.addCleanup(env.stop)

    def doc(self, nonce, t):
        with database(True) as con:
            with patch("approval.subjects.now", return_value=t):
                return subjects.create(con, self.student, nonce, self.student["id"], self.fx.pdf(), "Example",
                     [dict(subject="수학",page=0,x0=.2,x1=.8,y0=.2,y1=.3)], {"수학":self.teacher["id"]},
                     self.fx.users["deputy"]["id"], self.fx.users["principal"]["id"])

    def register(self):
        pub = ec.generate_private_key(ec.SECP256R1()).public_key().public_bytes(
            serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
        key = lambda v: base64.urlsafe_b64encode(v).decode().rstrip("=")
        subscription = {"endpoint":"https://fcm.googleapis.com/fcm/send/demo", "keys":{"p256dh":key(pub),"auth":key(b"Q"*16)}}
        notices.update(self.teacher, {"op":"subscribe","subscription":subscription})
        return subscription

    def test_window_grouping_and_stale_jobs(self):
        t = at(4,22)  # Friday -> Saturday
        self.register()
        first, second = self.doc("one",t), self.doc("two",t)
        notices.schedule(t)
        self.assertEqual(notices.inbox(self.teacher)["items"], [])
        start = at(5,8)
        notices.schedule(start)
        self.assertEqual(notices.inbox(self.teacher)["unread"], 2)
        notices.schedule(start + 5*3600-1)
        self.assertEqual(notices.inbox(self.teacher)["unread"], 2)
        notices.schedule(start + 5*3600)
        self.assertIn("2건", notices.inbox(self.teacher)["items"][0]["body"])
        with database() as con:
            tasks = [dict(r) for r in con.execute("SELECT * FROM approval_tasks WHERE uid=? AND state='pending'",
                                                (self.teacher["id"],))]
        for task in tasks:
            subjects.act(self.teacher, task["doc"], {"task":task["id"],"action":"complete","version":task["version"]})
        calls = []
        notices.flush(lambda:start+5*3600, lambda job: calls.append(job) or 201)
        self.assertFalse(calls)
        self.assertEqual(notices.interval("principal", at(4,8)), 10800)
        self.assertEqual(notices.interval("principal", start), 10800)
        self.assertEqual(notices.interval("manager", at(4,8)), 7200)
        self.assertNotEqual(first["id"], second["id"])

    def test_staggered_filings_share_a_single_recipient_reminder(self):
        start = at(2, 9)
        self.doc("early", start)
        notices.schedule(start)
        self.doc("late", start + 3600)
        notices.schedule(start + 3600)
        notices.schedule(start + 7200)
        notices.schedule(start + 10800)
        reminders = [n for n in notices.inbox(self.teacher)["items"] if n["kind"] == "reminder"]
        self.assertEqual(len(reminders), 1)
        self.assertIn("2건", reminders[0]["body"])

    def test_manual_quiet_hours_scope_and_channel(self):
        self.register()
        night = at(5,23)
        request = {"target":"person","uid":self.teacher["id"],"title":"교직원 안내","body":"확인해 주세요.",
                   "push":True,"in_app":False}
        self.assertEqual(notices.manual(self.admin, request, lambda:night), {"confirmation":True})
        with self.assertRaises(Issue):
            notices.manual(self.teacher, {**request,"confirmed":True}, lambda:night)
        self.assertEqual(notices.manual(self.admin, {**request,"confirmed":True}, lambda:night), {"count":1})
        self.assertFalse(notices.inbox(self.teacher)["items"])
        self.assertEqual(notices.inbox(self.admin)["history"][0]["recipients"], [self.teacher["id"]])
        sent = []
        notices.flush(lambda:night, lambda job: sent.append(job) or 201)
        self.assertEqual(len(sent),1)
        self.assertEqual(notices.update(self.teacher, {"op":"open", "id":sent[0]["notice"]})["body"], request["body"])
        with self.assertRaises(Issue):
            notices.update(self.fx.users["deputy"], {"op":"open", "id":sent[0]["notice"]})
        notices.flush(lambda:night, lambda job: self.fail("duplicate delivery"))
        with self.assertRaises(Issue):
            notices.inbox(self.student)

    def test_lost_subscription_and_trusted_endpoints(self):
        subscription = self.register()
        for url in ("https://127.0.0.1/x", "https://example.org/fcm.googleapis.com",
                    "https://fcm.googleapis.com.example.org/test", "https://fcm.googleapis.com:8443/test"):
            with self.assertRaises(Issue):
                notices.update(self.teacher, {"op":"subscribe","subscription":{**subscription,"endpoint":url}})
        self.doc("three",at(2,9))
        notices.schedule(at(2,9))
        notices.flush(lambda:at(2,9), lambda _:410)
        with database() as con:
            self.assertEqual(con.execute("SELECT count(*) FROM push_subscriptions").fetchone()[0], 0)

    def test_inbox_read_is_bound_to_owner(self):
        self.doc("four",at(2,9))
        notices.schedule(at(2,9))
        n = notices.inbox(self.teacher)["items"][0]
        notices.update(self.fx.users["deputy"], {"op":"read","id":n["id"]})
        self.assertEqual(notices.inbox(self.teacher)["unread"],1)
        notices.update(self.teacher, {"op":"read","id":n["id"]})
        self.assertEqual(notices.inbox(self.teacher)["unread"],0)

    def test_encrypted_vapid_request(self):
        from tempfile import NamedTemporaryFile

        import requests

        subscription = self.register()
        response = requests.Response()
        response.status_code = 201
        with NamedTemporaryFile() as private_key:
            private_key.write(ec.generate_private_key(ec.SECP256R1()).private_bytes(
                serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
            private_key.flush()
            with patch.dict("os.environ", {"DICS_VAPID_PRIVATE_KEY":private_key.name}):
                with patch.object(requests.Session, "request", return_value=response) as http:
                    status = notices._send({**subscription["keys"], "endpoint":subscription["endpoint"],
                                            "notice":9, "kind":"manual", "doc":None})
        self.assertEqual(status,201)
        args, kwargs = http.call_args
        self.assertEqual(args[:2], ("POST", subscription["endpoint"]))
        self.assertFalse(kwargs["allow_redirects"])
        headers = {k.lower(): v for k,v in kwargs["headers"].items()}
        self.assertEqual(headers["content-encoding"], "aes128gcm")
        self.assertTrue(headers["authorization"].startswith("vapid "))
        self.assertNotIn(b"manual", kwargs["data"])
