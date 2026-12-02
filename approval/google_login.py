"""Server-side Google OpenID Connect for allow-listed staff Gmail accounts."""

import base64
import hashlib
import os
import secrets
from urllib.parse import urlencode
import urllib.request
import json

from .core import NoRedirect
from .db import Issue, database, now
from .identity import digest


def configured():
    return all(os.getenv(name) for name in ("GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET"))


def start(role, origin):
    if not configured():
        raise Issue("Google 로그인 연결 설정이 필요합니다.", 503)
    if role not in ("staff", "admin"):
        raise Issue("교직원 또는 관리자 권한을 선택해 주세요.")
    nonce, verifier = secrets.token_urlsafe(32), secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    with database(True) as con:
        t = now()
        con.execute("DELETE FROM oauth_states WHERE expires<=?", (t,))
        con.execute("INSERT INTO oauth_states VALUES(?,?,?,?)", (nonce, verifier, role, t + 600))
    return nonce, "https://accounts.google.com/o/oauth2/v2/auth?" + urlencode({
        "client_id": os.environ["GOOGLE_CLIENT_ID"],
        "redirect_uri": origin + "/api/google/callback",
        "response_type": "code", "scope": "openid email", "state": nonce, "nonce": nonce,
        "code_challenge": challenge, "code_challenge_method": "S256", "prompt": "select_account",
    })


def exchange(code, verifier, origin):
    from google.auth.transport.requests import Request
    from google.oauth2 import id_token

    req = urllib.request.Request("https://oauth2.googleapis.com/token", data=urlencode({
        "code": code, "client_id": os.environ["GOOGLE_CLIENT_ID"],
        "client_secret": os.environ["GOOGLE_CLIENT_SECRET"], "code_verifier": verifier,
        "redirect_uri": origin + "/api/google/callback", "grant_type": "authorization_code",
    }).encode(), headers={"Content-Type": "application/x-www-form-urlencoded"})
    try:
        with urllib.request.build_opener(NoRedirect()).open(req, timeout=10) as res:
            token = json.loads(res.read(32_000))["id_token"]
        return id_token.verify_oauth2_token(token, Request(), os.environ["GOOGLE_CLIENT_ID"])
    except Exception as exc:
        raise Issue("Google 계정을 확인하지 못했습니다. 다시 로그인해 주세요.", 401) from exc


def finish(state, cookie, code, origin):
    if not all(isinstance(v, str) and 0 < len(v) < 3000 for v in (state, cookie, code)) or not secrets.compare_digest(state, cookie):
        raise Issue("로그인 요청이 만료되었습니다.", 401)
    with database(True) as con:
        item = con.execute("SELECT * FROM oauth_states WHERE nonce=? AND expires>?", (state, now())).fetchone()
        if not item:
            raise Issue("로그인 요청이 만료되었습니다.", 401)
        con.execute("DELETE FROM oauth_states WHERE nonce=?", (state,))
    claims = exchange(code, item["verifier"], origin)
    email, subject = str(claims.get("email", "")).lower(), claims.get("sub")
    if (claims.get("nonce") != state or claims.get("email_verified") is not True
            or not email.endswith("@gmail.com") or not isinstance(subject, str) or not subject):
        raise Issue("확인된 개인 Gmail 계정을 사용해 주세요.", 403)
    with database(True) as con:
        users = con.execute("SELECT id,auth_subject FROM users WHERE lower(trim(email))=? AND role=? AND active=1",
                            (email, item["role"])).fetchall()
        if len(users) != 1 or users[0]["auth_subject"] not in (None, "google:" + subject):
            raise Issue("관리자가 등록한 Gmail 계정만 사용할 수 있습니다.", 403)
        user = users[0]
        con.execute("UPDATE users SET auth_subject=? WHERE id=?", ("google:" + subject, user["id"]))
        t = now()
        raw = secrets.token_urlsafe(32)
        con.execute("INSERT INTO sessions VALUES(?,?,?,?)", (digest(raw), user["id"], t, t + 28800))
        return raw
