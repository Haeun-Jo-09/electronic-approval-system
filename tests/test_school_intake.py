import hashlib
import io
import unittest
from unittest.mock import patch

import pymupdf as pdf
from PIL import Image

from approval import queries, school_form as form, school_intake as intake, school_roster
from approval.db import Issue, database
from tests.support import Fixture


class PaperIntake(unittest.TestCase):

    def setUp(self):
        self.fx = Fixture()
        self.addCleanup(self.fx.close)
        self.student = self.fx.users["2601"]
        self.office = self.fx.users["office"]
        self.config = {
            "manager": "deputy",
            "principal": "principal",
            "students": {
                "2601": "A",
                "2602": "B"
            },
            "classes": {
                "A": {
                    "수학": "teacher",
                    "과학": "deputy"
                },
                "B": {
                    "수학": "deputy"
                }
            },
        }
        school_roster.configure(self.config)

    def sample(self, **kwargs):
        return intake.fixture_scan(self.student, [("수학", "Computer exercise")], **kwargs)

    @staticmethod
    def edit(raw, changes):
        with pdf.open(stream=raw, filetype="pdf") as doc:
            changes(doc[0])
            return doc.tobytes(no_new_id=True)

    def assert_blocked(self, raw):
        with self.assertRaises(Issue):
            intake.submit(self.student, "blocked", raw, "computer.pdf")
        with database() as con:
            self.assertEqual(con.execute("SELECT count(*) FROM docs").fetchone()[0], 0)

    def test_raster_and_transport_retry(self):
        with pdf.open(stream=self.sample(), filetype="pdf") as doc:
            pix = doc[0].get_pixmap(matrix=pdf.Matrix(1.8, 1.8), alpha=False)
            image = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
            shifted = Image.new("RGB", (pix.width + 20, pix.height + 30), "white")
            shifted.paste(image, (10, 18))
            buf = io.BytesIO()
            shifted.save(buf, format="JPEG", quality=89)
        raw = buf.getvalue()
        receipt = intake.submit(self.office, "nonce", raw, "scanned.jpg")
        with patch("approval.identity.lookup", side_effect=Issue("offline", 503)):
            replay = intake.submit(self.office, "nonce", raw, "scanned.jpg")
        self.assertEqual(receipt["id"], replay["id"])
        with self.assertRaises(Issue):
            intake.submit(self.office, "nonce", self.sample(), "scanned.jpg")

    @staticmethod
    def draw_faint_signature(page):
        x, y = form.SIGNATURE[:2]
        page.draw_polyline([(x + dx, y + dy) for dx, dy in ((10, 12), (17, 22), (23, 11), (38, 20))],
                           color=(.78,) * 3, width=2)

    def test_missing_or_blurry_signature(self):
        unsigned = self.sample(signature=False)
        self.assert_blocked(unsigned)
        self.assert_blocked(self.edit(unsigned, self.draw_faint_signature))

    def test_speckled_blank_signature_is_not_a_signature(self):

        def add_dust(page):
            for i in range(30):
                x = form.SIGNATURE[0] + 5 + (i * 17) % 181
                y = form.SIGNATURE[1] + 3 + (i * 11) % 31
                page.draw_circle((x, y), .85, color=None, fill=(.1, .1, .1))

        self.assert_blocked(self.edit(self.sample(signature=False), add_dust))

    def test_missing_faint_multiple_subjects_and_unmarked_written_row(self):
        raw = self.sample()
        y = form.TOP + form.PITCH / 2
        x = form.SUBJECT_X + form.SPACING
        self.assert_blocked(self.edit(raw, lambda p: p.draw_circle((x, y), 5, fill=(0, 0, 0))))
        self.assert_blocked(
            self.edit(raw, lambda p: p.draw_circle((x, y), 4, fill=(.8, ) * 3, color=None))
        )
        self.assert_blocked(
            self.edit(raw, lambda p: form.text(p, 55, y + 58, "Second activity", 12))
        )
        self.assert_blocked(
            self.edit(
                raw, lambda p: p.draw_rect(
                    (form.SUBJECT_X - 7, y - 7, form.SUBJECT_X + 7, y + 7), fill=(1, ) * 3, color=
                    None
                )
            )
        )

    def test_name_number_and_blank_template(self):
        foreign = dict(self.student, label="different")
        self.assert_blocked(intake.fixture_scan(foreign))
        wrong_number = dict(self.student, login="2602")
        self.assert_blocked(intake.fixture_scan(wrong_number))
        self.assert_blocked(intake.template(self.student))
        self.assert_blocked(self.fx.pdf())

    def test_class_and_catalog_identity(self):
        raw = self.sample()
        self.config["classes"]["A"] = {"과학": "teacher", "수학": "deputy", "역사": "teacher"}
        school_roster.configure(self.config)
        self.assert_blocked(raw)
        raw = self.sample()
        receipt = intake.submit(self.student, "new", raw, "new.pdf")
        with database() as con:
            teacher = con.execute(
                "SELECT uid FROM approval_tasks WHERE doc=? AND kind='subject'", (receipt["id"], )
            ).fetchone()[0]
        self.assertEqual(teacher, self.fx.users["deputy"]["id"])

    def test_multiple_subject_sheets_bind_previous_signature_and_every_student(self):
        subjects = {f"subject{i}": "teacher" for i in range(10)}
        self.config["classes"] = {"A": subjects, "B": subjects}
        school_roster.configure(self.config)
        items = [("subject0", "Computer reading"), ("subject9", "Computer writing")]
        scan = intake.fixture_scan(self.student, items)
        other = intake.fixture_scan(self.fx.users["2602"], items)
        with pdf.open(stream=scan,
                      filetype="pdf") as first, pdf.open(stream=other, filetype="pdf"
                                                         ) as second, pdf.open() as mix:
            mix.insert_pdf(first, from_page=0, to_page=0)
            mix.insert_pdf(second, from_page=1, to_page=1)
            self.assert_blocked(mix.tobytes())
        receipt = intake.submit(self.student, "multiple", scan, "sheets.pdf")
        with database() as con:
            pages = list(
                con.execute(
                    "SELECT page,subject FROM approval_lines WHERE doc=? ORDER BY id",
                    (receipt["id"], )
                )
            )
        self.assertEqual([tuple(row) for row in pages], [(0, "subject0"), (1, "subject9")])

    def test_expired_session_after_read(self):
        with patch("approval.identity.session", side_effect=[self.student, Issue("expired", 401)]):
            with self.assertRaisesRegex(Issue, "expired"):
                intake.submit(self.student, "gone", self.sample(), "form.pdf", token="expired")
        with database() as con:
            self.assertEqual(con.execute("SELECT count(*) FROM docs").fetchone()[0], 0)

    def test_rejected_scan_is_not_a_fresh_application(self):
        raw = self.sample()
        doc = intake.submit(self.student, "first", raw, "old.pdf")
        with database(True) as con:
            con.execute("UPDATE docs SET status='rejected' WHERE id=?", (doc["id"], ))
        with self.assertRaisesRegex(Issue, "학생리더 서명"):
            intake.submit(self.student, "second", raw, "new.pdf")
        with database() as con:
            self.assertEqual(con.execute("SELECT count(*) FROM docs").fetchone()[0], 1)

    def test_review_cannot_waive_missing_signature_or_add_a_row(self):
        unsigned = self.sample(signature=False)
        with self.assertRaises(Issue):
            intake.submit(self.student, "unsigned", unsigned, "paper.pdf", allow_queue=True, manual_review=True)
        faint = self.edit(unsigned, self.draw_faint_signature)
        pending = intake.submit(self.student, "faint", faint, "paper.pdf", allow_queue=True)
        self.assertEqual(pending["verification"], "review")
        key = pending["queue_id"]
        info = intake.review_info(self.office, key)
        self.assertIn("signature", info["review"])
        for user in [self.student, self.fx.users["teacher"]]:
            with self.assertRaises(Issue):
                intake.review_info(user, key)
            with self.assertRaises(Issue):
                intake.review_scan(user, key, {"signature": True})
        with self.assertRaises(Issue):
            intake.review_scan(self.office, key, {"signature": True, "subjects": {"0:9": "수학"}})
        with self.assertRaises(Issue):
            intake.review_scan(self.office, key, {"signature": False})
        doc = intake.review_scan(self.office, key, {"signature": True, "subjects": {"0:0": "과학"}})
        with database() as con:
            self.assertEqual(con.execute("SELECT body FROM scan_originals WHERE doc=?", (doc["id"],)).fetchone()[0], faint)
            self.assertEqual(con.execute("SELECT subject FROM approval_lines WHERE doc=?", (doc["id"],)).fetchone()[0], "과학")
            self.assertEqual(con.execute("SELECT actor FROM events WHERE doc=? AND action='scan_correct'",
                                         (doc["id"],)).fetchone()[0], self.office["id"])
            self.assertEqual(con.execute("SELECT COUNT(*) FROM docs").fetchone()[0], 1)
        archive, _ = queries.final_file(self.office, doc["id"], archive=True)
        with pdf.open(stream=archive, filetype="pdf") as parsed:
            certificate = "".join("".join(page.get_text() for page in parsed).split())
        self.assertIn(hashlib.sha256(faint).hexdigest(), certificate)
        with self.assertRaises(Issue):
            intake.review_scan(self.office, key, {"signature": True})

    def test_roster_recovery_replays_same_receipt_without_skipping_requested_review(self):
        raw = self.sample()
        with patch("approval.identity.lookup", side_effect=Issue("offline", 503)):
            auto = intake.submit(self.office, "autoroute", raw, "paper.pdf", allow_queue=True)
            self.assertEqual(auto, intake.submit(self.office, "autoroute", raw, "paper.pdf", allow_queue=True))
            manual = intake.submit(self.office, "check", raw, "paper.pdf", allow_queue=True, manual_review=True)
        self.assertEqual((auto["verification"], manual["verification"]), ("core", "core"))
        with database() as con:
            due = con.execute("SELECT MAX(next_attempt) FROM school_scan_queue").fetchone()[0]
        intake.retry_due(due)
        intake.retry_due(due + 150)
        with database() as con:
            result = con.execute("SELECT nonce,status,reason FROM school_scan_queue ORDER BY id").fetchall()
            self.assertEqual([(r["nonce"],r["status"]) for r in result], [("autoroute","registered"),("check","waiting")])
            self.assertEqual(result[1]["reason"], "review")
            self.assertEqual(con.execute("SELECT COUNT(*) FROM docs").fetchone()[0], 1)
        doc = intake.review_scan(self.office, manual["queue_id"], {"subjects": {"0:0":"수학"}})
        retry = intake.submit(self.office, "check", raw, "paper.pdf", allow_queue=True)
        self.assertEqual(doc["id"], retry["id"])
