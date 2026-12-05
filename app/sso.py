"""Bir marta kirish (SSO): M OS bo'lim tizimiga (masalan Falco OS) qisqa muddatli imzolangan token beradi.

Token - standart JWT (HS256). Har bir tizimning o'z maxfiy kaliti (sso_secret) bor.
Tizim tokenni tekshiradi va foydalanuvchini o'zida tizimga kiritadi.
Maydonlar:
  iss  = "m-os"           aud = tizim kodi (masalan "falco-os")
  sub  = email            name, role (admin/executive/head/member)
  dept = bo'lim kodi      dept_role = head | member | viewer
  iat, exp (60 soniya)    jti = bir martalik raqam (qayta ishlatib bo'lmaydi)
"""
import base64
import hashlib
import hmac
import json
import secrets
import time

TOKEN_TTL = 60


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def new_secret():
    return secrets.token_urlsafe(32)


def make_token(secret, claims, ttl=TOKEN_TTL):
    now = int(time.time())
    payload = {"iss": "m-os", "iat": now, "exp": now + ttl, "jti": secrets.token_urlsafe(12), **claims}
    head = _b64(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    body = _b64(json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode())
    sig = _b64(hmac.new(secret.encode(), f"{head}.{body}".encode(), hashlib.sha256).digest())
    return f"{head}.{body}.{sig}"


def verify_token(secret, token, audience):
    """Bo'lim tizimi ichida ishlatiladigan tekshiruv (namuna va testlar uchun)."""
    try:
        head, body, sig = token.split(".")
    except ValueError:
        raise ValueError("bad token")
    expect = _b64(hmac.new(secret.encode(), f"{head}.{body}".encode(), hashlib.sha256).digest())
    if not hmac.compare_digest(expect, sig):
        raise ValueError("bad signature")
    data = json.loads(_unb64(body))
    if data.get("iss") != "m-os" or data.get("aud") != audience:
        raise ValueError("wrong audience")
    if int(data.get("exp", 0)) < time.time():
        raise ValueError("expired")
    return data
