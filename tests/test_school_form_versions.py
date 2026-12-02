import unittest

import pymupdf as pdf

from approval import school_intake, school_roster
from approval.db import Issue, database
from tests.support import Fixture


# Frozen 37-bit v1 signature for ["과학", "수학"]. Using today's renderer here
# would silently change the old paper each time the application layout changes.
V1_SCIENCE_MATH_CODE = "1011000111000000000001111000011110110"


def fill_activities(page):
    for y, x, activity in [(281, 328, "Plot the results"), (335, 359, "Check the data")]:
        page.insert_text((49, y), activity, fontsize=12)
        page.draw_circle((x, y), 5.4, color=None, fill=(0, 0, 0))


def sign(page, y):
    page.draw_polyline([(365, y + 12), (371, y), (378, y + 16), (388, y + 4)],
                       color=(0, 0, 0), width=1.6)


def legacy_paper():
    with pdf.open() as doc:
        page = doc.new_page(width=595, height=842)
        for x, y in [(25, 24), (570, 24), (25, 818), (570, 818)]:
            page.draw_rect((x - 5, y - 5, x + 5, y + 5), color=None, fill=(0, 0, 0))
        for i, bit in enumerate(V1_SCIENCE_MATH_CODE):
            if bit == "1":
                x = 42 + 7 * i
                page.draw_rect((x, 94, x + 4, 101), color=None, fill=(0, 0, 0))
        for x, label in [(315, "과학"), (346, "수학")]:
            page.insert_text((x, 221), label, fontname="korea", fontsize=7)
        page.insert_text((45, 163), "2601", fontsize=15)
        page.insert_text((162, 163), "Demo Student", fontsize=15)
        sign(page, 148)
        fill_activities(page)
        return doc.tobytes(deflate=True)


class SchoolFormVersions(unittest.TestCase):
    def setUp(self):
        self.fx = Fixture()
        self.addCleanup(self.fx.close)
        self.student = dict(self.fx.users["2601"], label="Demo Student")
        self.configure({"과학": "science", "수학": "teacher"})

    def configure(self, subjects):
        school_roster.configure({
            "manager": "deputy", "principal": "principal",
            "students": {"2601": "2-1"}, "classes": {"2-1": subjects},
        })

    def submit_subjects(self, raw, nonce):
        doc = school_intake.submit(self.student, nonce, raw, nonce + ".pdf")
        with database() as con:
            return [row[0] for row in con.execute(
                "SELECT subject FROM approval_lines WHERE doc=? ORDER BY id", (doc["id"],))]

    def test_same_column_marks_route_to_the_printed_subjects_on_each_version(self):
        self.assertEqual(self.submit_subjects(legacy_paper(), "old"), ["과학", "수학"])
        with pdf.open(stream=school_intake.template(self.student), filetype="pdf") as doc:
            page = doc[0]
            sign(page, 60)
            page.insert_text((360, 163), "2026-12-02", fontsize=12)
            fill_activities(page)
            self.assertEqual(self.submit_subjects(doc.tobytes(), "new"), ["수학", "과학"])

    def test_date_written_in_old_signature_position_cannot_authorize_new_form(self):
        with pdf.open(stream=school_intake.template(self.student), filetype="pdf") as doc:
            page = doc[0]
            page.insert_text((360, 163), "2026-12-02", fontsize=12)
            fill_activities(page)
            with self.assertRaisesRegex(Issue, "서명"):
                self.submit_subjects(doc.tobytes(), "unsigned")

    def test_current_header_and_subject_labels_fit_their_printed_fields(self):
        expected = [
            "수학", "과학", "역사", "한국사", "중국어", "Capstone Project",
            "대회준비", "토플", "SAT", "AP", "신앙", "기타",
        ]
        self.configure(dict.fromkeys(reversed(expected), "teacher"))
        with pdf.open(stream=school_intake.template(self.student), filetype="pdf") as doc:
            self.assertEqual(len(doc), 2)
            for page_no, page in enumerate(doc):
                signature = page.search_for("컴퓨터감독자(학생리더) 서명")[0]
                self.assertLess(signature.y1, page.search_for("학번")[0].y0)
                self.assertTrue(page.search_for("작성일"))
                date_box = page.get_pixmap(clip=(354, 144, 545, 171), colorspace=pdf.csGRAY)
                self.assertEqual(min(date_box.samples), 255, "the date area must be writable")
                for i, label in enumerate(expected[page_no * 8:(page_no + 1) * 8]):
                    x = 328 + i * 31
                    header = page.get_text(clip=(x - 14, 227, x + 14, 249)).strip()
                    self.assertEqual(header, str(i + 1))
                    left, top = 36 + (i % 2) * 263, 702 + (i // 2) * 20
                    entry = page.get_text(clip=(left, top, left + 262, top + 14))
                    self.assertEqual(" ".join(entry.split()), f"{i + 1}. {label}")
