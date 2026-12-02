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


def post(path, data, bearer=None, service=False, method="POST"):
    origin = os.getenv("CORE_SUPABASE_URL", "").rstrip("/")
    key = os.getenv("CORE_LOOKUP_KEY" if service else "CORE_PUBLISHABLE_KEY", "")
    if urlsplit(origin).scheme != "https" or not key:
        raise Issue("학교 CORE 연결 설정이 필요합니다.", 503)
    headers = {"Content-Type": "application/json", "apikey": key}
    if bearer:
        headers["Authorization"] = "Bearer " + bearer
    elif key.startswith("eyJ"):
        headers["Authorization"] = "Bearer " + key
    req = urllib.request.Request(
        origin + path, data=json.dumps(data).encode(), headers=headers, method=method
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
    return (
        (uid(data["core_student_id"]), str(data.get("name") or ""))
        if isinstance(data, dict) and data.get("student_no") == number
        else None
    )
