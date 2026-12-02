"""Printed form and raster reader share the same A4 coordinates (points)."""

import hashlib
import io
import json
import re
import os
import subprocess
import unicodedata

import pymupdf as pdf
from PIL import Image, ImageChops, ImageFilter, ImageOps

from . import scans
from .db import Issue

W, H = 595, 842
SCALE = 2
ROWS, COLUMNS = 8, 8
TOP, PITCH = 254, 54
CONTENT_X = (42, 307)
SUBJECT_X, SPACING = 328, 31
SIGNATURE = (350, 52, 549, 89)
LEGACY_SIGNATURE = (350, 139, 549, 176)
WRITTEN_DATE = (350, 140, 549, 175)
STANDARD_SUBJECTS = (
    "수학", "과학", "역사", "한국사", "중국어", "Capstone Project", "대회준비", "토플", "SAT", "AP", "신앙", "기타",
)
NUMBER = (43, 140, 139, 175)
NAME = (160, 140, 321, 175)
MARKERS = ((25, 24), (570, 24), (25, 818), (570, 818))
RESCAN = "지정 양식의 네 모서리가 모두 보이도록 똑바로 다시 스캔해 주세요."


def groups(subjects, version=2):
    if version == 2:
        subjects = ([name for name in STANDARD_SUBJECTS if name in subjects]
                    + [name for name in subjects if name not in STANDARD_SUBJECTS])
    return [subjects[n:n + COLUMNS] for n in range(0, len(subjects), COLUMNS)]


def layout_code(subjects, version=2):
    raw = json.dumps(["DICS-subjects-A4", version, subjects], ensure_ascii=False).encode()
    return "10110" + "".join(f"{b:08b}" for b in hashlib.sha256(raw).digest()[:4])


def font_for(text):
    return "helv" if text.isascii() else "korea"


def text(page, x, y, value, size, color=(0.10, 0.16, 0.22)):
    page.insert_text((x, y), value, fontname=font_for(value), fontsize=size, color=color)


def value_text(page, field, value):
    if value:
        face = font_for(value)
        base = pdf.get_text_length(value, fontname=face, fontsize=1)
        size = min(15, (field[2] - field[0] - 5) / max(1, base))
        text(page, field[0] + 2, field[1] + 23, value, size, (0, 0, 0))


def cell(page, box):
    page.draw_rect(pdf.Rect(box), color=(.66, .69, .72), width=.6)


def subject_key(page, labels):
    # Numbers repeat above the bubbles and beside the full names. This leaves
    # space for long titles such as Capstone Project without tiny print.
    for i, label in enumerate(labels):
        column_x = SUBJECT_X + SPACING * i
        text(page, column_x - 3, 241, str(i + 1), 11)
        x, y = 39 + (i % 2) * 263, 712 + (i // 2) * 20
        text(page, x, y, str(i + 1) + ".", 10)
        start = 0
        for end in range(1, len(label) + 1):
            line = label[start:end]
            if pdf.get_text_length(line, fontname=font_for(line), fontsize=9) > 242:
                text(page, x + 16, y, line[:-1], 9)
                y += 10
                start = end - 1
        text(page, x + 16, y, label[start:], 9)


def render(subjects, number="", name="", classroom=""):
    with pdf.open() as doc:
        for labels in groups(subjects):
            page = doc.new_page(width=W, height=H)
            for x, y in MARKERS:
                page.draw_rect((x - 5, y - 5, x + 5, y + 5), color=None, fill=(0, 0, 0))
            text(page, 39, 64, "컴퓨터실 사용 기안서", 24)
            text(page, 39, 83, "학생리더의 서명을 받은 뒤, 종이 전체를 스캔해 주세요.", 10)
            for i, bit in enumerate(layout_code(labels)):
                if bit == "1":
                    x = 42 + 7 * i
                    page.draw_rect((x, 94, x + 4, 101), color=None, fill=(0, 0, 0))
            for label, field in (("컴퓨터감독자(학생리더) 서명", SIGNATURE), ("학번", NUMBER),
                                 ("학생 이름", NAME), ("작성일", WRITTEN_DATE)):
                text(page, field[0], field[1] - 8, label, 10)
                cell(page, (field[0] - 2, field[1] - 2, field[2] + 2, field[3] + 2))
            value_text(page, NUMBER, number)
            value_text(page, NAME, name)
            text(page, 39, 188, "학년(반)  " + (classroom or "____________"), 9)
            text(page, 39, 206, "아래 과목표에서 번호를 찾고, 활동마다 오른쪽 번호 한 칸을 칠하세요.", 9)
            text(page, 39, 241, "활동 내용", 13)
            text(page, 320, 221, "과목(목적) 번호", 10)
            subject_key(page, labels)
            for r in range(ROWS):
                y = TOP + PITCH * r
                cell(page, (39, y, 556, y + PITCH))
                for j in range(len(labels)):
                    page.draw_circle(
                        (SUBJECT_X + SPACING * j, y + PITCH / 2), 5.4, color=(.30, .34, .39),
                        width=.8
                    )
            page.draw_line((314, TOP), (314, TOP + ROWS * PITCH), color=(.66, .69, .72), width=.6)
            text(page, 39, 700, "과목(목적) 번호표", 10)
            text(page, 39, 799, "여러 과목에 해당하면 같은 활동을 과목별로 나누어 적으세요.", 9)
            text(page, 39, 814, "사용 기한은 교장 선생님의 최종 승인 시점부터 7일입니다.", 9)
        return doc.tobytes(garbage=4, deflate=True, no_new_id=True)


def _region(img, box):
    return img.crop(tuple(round(v * SCALE) for v in box))


def _aligned(page):
    if abs(page.rect.width / page.rect.height - W / H) > .15:
        raise Issue(RESCAN)
    pix = page.get_pixmap(
        matrix=pdf.Matrix(W * SCALE / page.rect.width, H * SCALE / page.rect.height),
        colorspace=pdf.csRGB, alpha=False
    )
    img = Image.frombytes("RGB", (pix.width, pix.height),
                          pix.samples).resize((W * SCALE, H * SCALE))
    tiny = img.convert("L").resize((W, H))
    anchors = []
    for x, y in MARKERS:
        left, top = max(0, x - 24), max(0, y - 23)
        region = tiny.crop((left, top, min(W, x + 25), min(H, y + 24)))
        dark = region.point(lambda p: 255 if p < 105 else 0).filter(ImageFilter.MinFilter(7))
        area = dark.getbbox()
        if not area or not 1 <= area[2] - area[0] <= 11 or not 1 <= area[3] - area[1] <= 11:
            raise Issue(RESCAN)
        anchors.append((left + (area[0] + area[2]) / 2, top + (area[1] + area[3]) / 2))
    tl, tr, bl, br = anchors
    ax, ay = (tr[0] - tl[0]) / 545, (tr[1] - tl[1]) / 545
    bx, by = (bl[0] - tl[0]) / 794, (bl[1] - tl[1]) / 794
    if abs(tl[0] + 545 * ax + 794 * bx - br[0]) > 2 or abs(tl[1] + 545 * ay + 794 * by - br[1]) > 2:
        raise Issue(RESCAN)
    cx = (tl[0] - 25 * ax - 24 * bx) * SCALE
    cy = (tl[1] - 25 * ay - 24 * by) * SCALE
    return img.transform(
        img.size, Image.Transform.AFFINE, (ax, bx, cx, ay, by, cy),
        resample=Image.Resampling.BILINEAR, fillcolor='white'
    )


def _ink(region, cutoff=170):
    return region.point(lambda p: 255 if p < cutoff else 0)


def _ratio(region, limit):
    hist = region.histogram()
    return sum(hist[:limit]) / (region.width * region.height)


def _field_ocr(image, lang, digits=False):
    out = io.BytesIO()
    bordered = ImageOps.expand(image, border=12, fill=255)
    bordered.save(out, format="PNG")
    command = ["tesseract", "stdin", "stdout", "-l", lang, "--psm", "7"]
    if digits:
        command += ["-c", "tessedit_char_whitelist=0123456789"]
    try:
        result = subprocess.run(
            command, input=out.getvalue(), capture_output=True, check=True, timeout=8
        )
        return result.stdout.decode(errors="replace").strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def _typed_matches(image, field, expected):
    # A printed personal form can be read even on hosts without a Korean OCR pack.
    # Compare visible ink at each glyph, never hidden PDF text or a filename.
    with pdf.open() as doc:
        p = doc.new_page(width=W, height=H)
        value_text(p, field, expected)
        pix = p.get_pixmap(
            matrix=pdf.Matrix(SCALE, SCALE), clip=field, colorspace=pdf.csGRAY, alpha=False
        )
        ref = Image.frombytes("L", (pix.width, pix.height), pix.samples)
    a, b = _ink(image), _ink(ref)
    ab, bb = a.getbbox(), b.getbbox()
    if not ab or not bb:
        return False
    a, b = a.crop(ab), b.crop(bb)
    if abs(a.width / b.width - 1) > .06 or abs(a.height / b.height - 1) > .14:
        return False
    a = a.resize(b.size, Image.Resampling.NEAREST)
    # Whole-field agreement alone could accept a changed letter in a long name.
    diff = ImageChops.difference(a, b)
    step = max(4, b.width // max(1, len(expected)))
    for x in range(0, b.width, step):
        box = (x, 0, min(b.width, x + step), b.height)
        expected_ink = b.crop(box).histogram()[255]
        if diff.crop(box).histogram()[255] > max(2, expected_ink * .17):
            return False
    return True


def number_from_page(gray, expected=None):
    region = _region(gray, NUMBER)
    if expected and _typed_matches(region, NUMBER, expected):
        return expected
    value = _field_ocr(region, "eng", True)
    if not re.fullmatch(r"[0-9]{4}", value):
        raise Issue("학번을 판독할 수 없습니다. 종이의 학번을 확인하고 다시 스캔해 주세요.")
    return value


def check_name(region, expected):
    if not expected or not expected.strip():
        raise Issue("학생 명단의 이름을 확인할 수 없습니다.")
    if _typed_matches(region, NAME, expected):
        return
    observed = _field_ocr(region, os.getenv("DICS_OCR_LANG", "kor+eng"))

    def comparable(s):
        return "".join(unicodedata.normalize("NFKC", s).split()).casefold()

    if comparable(expected) != comparable(observed):
        raise Issue("학생 이름과 학번이 명단과 일치하는지 확인하고 종이를 다시 스캔해 주세요.")


def signature_present(region):
    mask = _ink(region, 155)
    if not mask.getbbox() or mask.histogram()[255] > region.width * region.height * .40:
        return False
    # Look for one connected pen stroke. Dust sprinkled across an empty box
    # may have the same total ink and bounding box as an actual signature.
    padded = ImageOps.expand(mask, border=1)
    pixels = bytearray(padded.tobytes())
    width = padded.width
    neighbors = (-1, 1, -width, width, -width - 1, -width + 1, width - 1, width + 1)
    for start, ink in enumerate(pixels):
        if not ink:
            continue
        stack = [start]
        pixels[start] = 0
        top, left = divmod(start, width)
        right, bottom, count = left, top, 0
        while stack:
            index = stack.pop()
            y, x = divmod(index, width)
            left, right = min(left, x), max(right, x)
            top, bottom = min(top, y), max(bottom, y)
            count += 1
            for delta in neighbors:
                other = index + delta
                if pixels[other]:
                    pixels[other] = 0
                    stack.append(other)
        box_area = (right - left + 1) * (bottom - top + 1)
        if right - left >= 19 and bottom - top >= 7 and 65 <= count < .85 * box_area:
            return True
    return False


def _content(gray, r):
    x0, x1 = CONTENT_X
    y0 = TOP + PITCH * r + 3
    y1 = TOP + PITCH * (r + 1) - 3
    area = _region(gray, (x0, y0, x1, y1))
    ink = _ink(area)
    box = ink.getbbox()
    if not box or ink.histogram()[255] < 12:
        if _ink(area, 225).histogram()[255] >= 40:
            raise Issue(f"{r + 1}줄의 활동 내용이 흐립니다. 선명하게 작성하고 다시 스캔해 주세요.")
        return None
    spans = []
    for x in range(box[0], box[2]):
        if ink.crop((x, box[1], x + 1, box[3])).getbbox():
            if spans and x <= spans[-1][1] + 2:
                spans[-1][1] = x + 1
            else:
                spans.append([x, x + 1])
    return {
        "x0": x0 / W,
        "x1": x1 / W,
        "y0": (y0 + max(0, box[1] - 4) / SCALE) / H,
        "y1": (y0 + min(area.height, box[3] + 4) / SCALE) / H,
        "ink": [[(x0 + left / SCALE) / W, (x0 + right / SCALE) / W] for left, right in spans]
    }


def identify_page(gray, layouts):
    code = ""
    for i in range(37):
        x = 42 + i * 7
        sample = _region(gray, (x + .9, 95, x + 3.1, 100))
        if _ratio(sample, 150) > .86:
            code += "1"
        elif _ratio(sample, 212) < .09:
            code += "0"
        else:
            raise Issue(RESCAN)
    if code not in layouts:
        raise Issue("현재 학교의 과목 양식이 아닙니다. 새 양식에 작성하고 다시 스캔해 주세요.")
    return layouts[code]


def parse_page(gray, labels, page_no, review=None, changes=None):
    lines = []
    for r in range(ROWS):
        marks = []
        unclear = False
        for j, label in enumerate(labels):
            x, y = SUBJECT_X + SPACING * j, TOP + PITCH * (r + .5)
            area = _region(gray, (x - 3, y - 3, x + 3, y + 3))
            if _ratio(area, 158) >= .65:
                marks.append(label)
            elif _ratio(area, 236) > .09:
                unclear = True
        content = _content(gray, r)
        if not marks and not content and not unclear:
            continue
        key = f"{page_no}:{r}"
        corrected = (changes or {}).get(key)
        if corrected is not None and (not content or corrected not in labels):
            raise Issue("원본에 활동이 있는 줄에서 해당 양식의 과목을 선택해 주세요.")
        if not content:
            raise Issue(f"{page_no + 1}쪽 {r + 1}줄의 활동 내용을 확인하고 다시 스캔해 주세요.")
        if (len(marks) != 1 or unclear) and corrected is None:
            if review is None:
                raise Issue(f"{page_no + 1}쪽 {r + 1}줄의 과목 표시 한 칸을 확인해 주세요.")
            review.append(key)
        lines.append(dict(content, subject=corrected or (marks[0] if len(marks) == 1 and not unclear else ""),
                          page=page_no, row=r, allowed=labels))
    return lines


def read_scan(content, filename, subjects, student_hint, review=None, changes=None, verified=False):
    body, title, _, _ = scans.scan(content, filename, read=False)
    layouts = {layout_code(labels, version): (labels, signature)
               for version, signature in ((1, LEGACY_SIGNATURE), (2, SIGNATURE))
               for labels in groups(subjects, version)}
    lines = []
    identity_fields = []
    with pdf.open(stream=body, filetype='pdf') as scanned, pdf.open() as normalized:
        for i, page in enumerate(scanned):
            image = _aligned(page)
            gray = image.convert("L")
            labels, signature = identify_page(gray, layouts)
            page_lines = parse_page(gray, labels, i, review, changes)
            sig = _region(gray, signature)
            if i == 0 and not signature_present(sig):
                light = _ink(sig, 228)
                box = light.getbbox()
                if (review is None or not box or light.histogram()[255] < 28
                        or box[2] - box[0] < 14 or box[3] - box[1] < 4):
                    raise Issue("학생리더의 서명이 없거나 흐립니다. 종이 서명을 확인하고 다시 스캔해 주세요.")
                if not verified:
                    review.append("signature")
            number = number_from_page(gray, student_hint)
            identity_fields.append((number, _region(gray, NAME)))
            lines.extend(page_lines)
            encoded = io.BytesIO()
            image.save(encoded, format="JPEG", quality=90)
            dst = normalized.new_page(width=W, height=H)
            dst.insert_image(dst.rect, stream=encoded.getvalue())
        if not lines:
            raise Issue("활동 내용과 과목을 한 줄 이상 작성하고 다시 스캔해 주세요.")
        file = normalized.tobytes(garbage=4, deflate=True, no_new_id=True)
    return file, title, lines, identity_fields
