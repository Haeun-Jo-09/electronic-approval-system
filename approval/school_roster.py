"""School-owned class lists and subject assignments, snapshotted on submission."""

import json

from .db import Issue, database, now, record, required, rows
from .identity import student_number


def initialize(con):
    con.execute(
        "CREATE TABLE IF NOT EXISTS school_directory (id INTEGER PRIMARY KEY CHECK(id=1), config TEXT NOT NULL)"
    )
    con.execute(
        """CREATE TABLE IF NOT EXISTS school_scan_receipts
                (doc INTEGER PRIMARY KEY REFERENCES docs, input_hash TEXT NOT NULL)"""
    )


def _label(value, key, limit=100):
    value = required(value, key, limit)
    if any(ord(c) < 32 for c in value):
        raise Issue(f"{key}에 줄바꿈을 사용할 수 없습니다.")
    return value


def configure(config):
    if not isinstance(config, dict):
        raise Issue("학교 배정표 형식을 확인해 주세요.")
    class_input = config.get("classes")
    students = config.get("students", {})
    if not isinstance(class_input,
                      dict) or not class_input or not isinstance(students, dict):
        raise Issue("학생별 학급과 학급별 과목 배정을 입력해 주세요.")
    with database(True) as con:
        staff = {
            r["login"]: r["id"]
            for r in con.execute("SELECT login,id FROM users WHERE role='staff' AND active=1")
        }

        def teacher(login):
            login = _label(login, "교직원 계정", 254)
            if login not in staff:
                raise Issue(f"등록된 교직원 계정이 아닙니다: {login}")
            return staff[login]

        classes = {}
        for classroom, subjects in class_input.items():
            if not isinstance(subjects, dict) or not subjects:
                raise Issue("각 학급에 한 과목 이상을 배정해 주세요.")
            key = _label(classroom, "학급")
            if key in classes:
                raise Issue("학급명이 중복되었습니다.")
            entries = {}
            for name, login in subjects.items():
                name = _label(name, "과목명", 48)
                if name in entries:
                    raise Issue("같은 학급의 과목명이 중복되었습니다.")
                entries[name] = teacher(login)
            classes[key] = entries
        roster = {}
        for number, classroom in students.items():
            if not isinstance(classroom, str) or classroom not in classes:
                raise Issue("학생의 학급과 과목 배정표를 대조해 주세요.")
            roster[student_number(number)] = classroom
        subjects = list(dict.fromkeys(name for entries in classes.values() for name in entries))
        if len(subjects) > 96:
            raise Issue("한 양식은 최대 96과목까지 지원합니다.")
        saved = {
            "manager": teacher(config.get("manager")),
            "principal": teacher(config.get("principal")),
            "students": roster,
            "classes": classes,
            "subjects": subjects
        }
        con.execute(
            "INSERT OR REPLACE INTO school_directory VALUES(1,?)",
            (json.dumps(saved, ensure_ascii=False), )
        )


def read(con):
    row = con.execute("SELECT config FROM school_directory WHERE id=1").fetchone()
    if not row:
        raise Issue("학교 학급·과목별 결재자 배정표를 먼저 설정해 주세요.", 503)
    return json.loads(row[0])


def classroom_for(config, number, core_class=None):
    classroom = core_class or config["students"].get(number)
    if classroom not in config["classes"]:
        raise Issue("학교 명단에 학생의 학급 배정이 없습니다. 담당자에게 확인해 주세요.")
    return classroom


def teachers(config, number, core_class=None):
    return config["classes"][classroom_for(config, number, core_class)]


def assign_teacher(user, data):
    from . import flow, school_admin, subjects

    if user["role"] != "admin":
        raise Issue("관리자 권한이 필요합니다.", 403)
    classroom = _label(data.get("classroom"), "학급")
    name = _label(data.get("subject"), "과목")
    uid = data.get("uid")
    with database(True) as con:
        cfg = read(con)
        if (classroom not in cfg["classes"] or name not in cfg["classes"][classroom]
                or type(uid) is not int or not con.execute(
                    "SELECT 1 FROM users WHERE id=? AND active=1 AND role='staff'", (uid,)).fetchone()):
            raise Issue("학급, 과목, 활성 교직원 계정을 확인해 주세요.")
        old = cfg["classes"][classroom][name]
        if old == uid:
            return
        cfg["classes"][classroom][name] = uid
        con.execute("UPDATE school_directory SET config=? WHERE id=1", (json.dumps(cfg, ensure_ascii=False),))
        # Pre-migration rows can be located by the existing demo/legacy class map.
        legacy = {number for number, room in cfg["students"].items() if room == classroom}
        candidates = rows(con, """SELECT t.*,m.classroom,u.login FROM approval_tasks t
              JOIN docs d ON d.id=t.doc LEFT JOIN school_status m ON m.doc=d.id
              LEFT JOIN users u ON u.id=d.owner WHERE d.status='pending'
              AND t.state='pending' AND t.kind='subject' AND t.subject=? AND t.uid=?""", (name, old))
        changed = []
        t = now()
        for task in candidates:
            if task["classroom"] != classroom and (task["classroom"] or task["login"] not in legacy):
                continue
            con.execute("""UPDATE approval_tasks SET uid=?,version=version+1,started=?,notified=NULL,
                          reason='',marks='[]' WHERE id=?""", (uid,t,task["id"]))
            con.execute("UPDATE docs SET stamp=stamp+1,updated=? WHERE id=?", (t,task["doc"]))
            school_admin.cancel(con, task["doc"], task["id"])
            updated = dict(task, uid=uid, version=task["version"] + 1)
            subjects.notify(con, updated, "assigned_transfer_" + str(updated["version"]))
            flow.log(con, flow.get(con, task["doc"]), "transfer", user["id"], name)
            changed.append(task["doc"])
        record(con, user["id"], "teacher_assignment", {"classroom": classroom, "subject": name,
                                                         "from": old, "to": uid, "pending": changed})
