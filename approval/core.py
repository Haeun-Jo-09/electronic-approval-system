"""DICS CORE Supabase Auth and two narrowly defined identity lookups."""

import json
import os
import urllib.error
import urllib.request
from urllib.parse import urlsplit
from uuid import UUID

from .db import Issue


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _request(path, data=None, bearer=None, service=False):
    origin = os.getenv("CORE_SUPABASE_URL", "").rstrip("/")
    key = os.getenv("CORE_LOOKUP_KEY" if service else "CORE_PUBLISHABLE_KEY", "")
    try:
        url = urlsplit(origin)
        valid = (url.scheme == "https" and url.hostname and url.username is None
                 and not (url.path or url.query or url.fragment))
    except ValueError:
        valid = False
    if not valid or not key:
        raise Issue("학교 CORE 연결 설정이 필요합니다.", 503)
    headers = {"Content-Type": "application/json", "apikey": key}
    if bearer:
        headers["Authorization"] = "Bearer " + bearer
    elif key.startswith("eyJ"):
        headers["Authorization"] = "Bearer " + key
    req = urllib.request.Request(
        origin + path, data=json.dumps(data).encode() if data is not None else None,
        headers=headers,
    )
    try:
        with urllib.request.build_opener(NoRedirect()).open(req, timeout=6) as res:
            return json.loads(res.read(32000))
    except urllib.error.HTTPError as exc:
        if path.startswith("/auth/") and exc.code in (400, 401, 403, 422):
            raise Issue("계정 또는 인증 정보가 일치하지 않습니다.", 401)
    except (ValueError, OSError):
        pass
    raise Issue("학교 CORE와 연결할 수 없습니다. 잠시 후 다시 시도해 주세요.", 503)


def post(path, data, bearer=None, service=False):
    return _request(path, data, bearer, service)


def check():
    """Check the configured interfaces without looking up a student."""
    missing = [name for name in ("CORE_SUPABASE_URL", "CORE_PUBLISHABLE_KEY", "CORE_LOOKUP_KEY")
               if not os.getenv(name)]
    if missing:
        raise Issue("설정이 필요한 항목: " + ", ".join(missing), 503)
    try:
        health = _request("/auth/v1/health")
    except Issue as exc:
        raise Issue("DICS-CORE 인증 서버 접근 실패. 프로젝트 주소와 공개 키 설정을 확인해 주세요.", 503) from exc
    if not isinstance(health, dict) or not isinstance(health.get("version"), str):
        raise Issue("DICS-CORE 인증 서버의 응답을 확인할 수 없습니다.", 503)
    try:
        # A null student number cannot match any roster entry.
        result = post("/rest/v1/rpc/approval_lookup_student", {"p_student_no": None}, service=True)
    except Issue as exc:
        raise Issue("DICS-CORE 단건 조회 준비 안 됨. 조회 함수 배포와 서버 키의 실행 권한을 확인해 주세요.", 503) from exc
    if result is not None:
        raise Issue("DICS-CORE 단건 조회가 학번 없는 요청에 값을 반환했습니다.", 503)


def uid(value):
    try:
        return str(UUID(str(value)))
    except ValueError:
        raise Issue("CORE 식별자를 확인할 수 없습니다.", 503)


def sign_in(email, password):
    result = post(
        "/auth/v1/token?grant_type=password", {"email": email, "password": password}
    )
    account = result.get("user") or {}
    if (
        not result.get("access_token")
        or str(account.get("email", "")).lower() != email.lower()
        or not account.get("email_confirmed_at")
    ):
        raise Issue("인증된 학교 계정을 확인해 주세요.", 403)
    return result["access_token"], uid(account.get("id"))


def student(number, pin):
    token, auth_id = sign_in(number + "@sp.dics.kr", pin)
    data = post("/rest/v1/rpc/sat_my_student", {}, token)
    if (
        not isinstance(data, dict)
        or data.get("student_no") != number
        or data.get("auth_user_id") != auth_id
    ):
        raise Issue("활성 학생 계정을 확인해 주세요.", 403)
    return uid(data.get("core_student_id")), str(data.get("name") or "")


def roster(number):
    data = post(
        "/rest/v1/rpc/approval_lookup_student", {"p_student_no": number}, service=True
    )
    if not isinstance(data, dict) or data.get("student_no") != number:
        return None
    room = data.get("class_label")
    if not isinstance(room, str) or not room.strip():
        raise Issue("DICS-Core의 현 학기 학년·반을 확인할 수 없습니다.", 503)
    return uid(data.get("core_student_id")), str(data.get("name") or ""), room, data.get("grade"), data.get("section")
