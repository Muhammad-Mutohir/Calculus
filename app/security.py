"""Xavfsizlik yordamchilari: parol siyosati, imzolangan qiymatlar, so'rovlar chastotasini cheklash."""
import hashlib
import hmac
import re
import time

from . import config, db

PASSWORD_MIN = 10
PASSWORD_MAX = 128

# Eng ko'p uchraydigan parollar (kichik harfda). Ro'yxat qisqa: asosiy himoya - uzunlik va xilma-xillik.
_COMMON = {
    "password", "password1", "password123", "passw0rd", "qwerty", "qwerty123", "qwertyuiop", "123456789", "1234567890",
    "12345678910", "iloveyou", "admin123", "administrator", "welcome1", "welcome123", "letmein", "football", "baseball",
    "dragon", "monkey", "sunshine", "princess", "abc123456", "aa123456", "1q2w3e4r5t", "1qaz2wsx3edc", "zxcvbnm123",
    "qwe123qwe", "parol123", "parol12345", "uzbekistan", "toshkent", "tashkent", "mcompany", "mcompany123", "demo1234",
    "changeme", "trustno1", "superman", "michael", "shadow", "master", "whatever", "freedom", "starwars",
}


def password_problem(pw, email="", full_name=""):
    """Parol zaif bo'lsa - xato matni kaliti (i18n), aks holda None."""
    if len(pw) < PASSWORD_MIN or len(pw) > PASSWORD_MAX:
        return "pw.err_length"
    if not (any(c.islower() for c in pw) and any(c.isupper() for c in pw) and any(c.isdigit() for c in pw)):
        return "pw.err_classes"
    low = pw.lower()
    base = re.sub(r"[\d\W_]+$", "", low)
    if low in _COMMON or base in _COMMON or len(set(low)) < 5 or re.search(r"(.)\1{3,}", low):
        return "pw.err_common"
    parts = set()
    local = (email or "").lower().split("@")[0]
    if local:
        parts |= {local} | set(re.split(r"[._+\-]+", local))
    parts |= set(re.split(r"[\s'ʻʼ‘’\-]+", (full_name or "").lower()))
    if any(len(p) >= 4 and p in low for p in parts):
        return "pw.err_personal"
    return None


# ---------- Imzolangan qiymat (forma vaqti va h.k.) ----------
def sign(value):
    mac = hmac.new(config.secret_key().encode(), str(value).encode(), hashlib.sha256).hexdigest()[:32]
    return f"{value}.{mac}"


def unsign(signed):
    """To'g'ri imzo bo'lsa qiymat, aks holda None."""
    value, _, mac = (signed or "").rpartition(".")
    if not value or not mac:
        return None
    return value if hmac.compare_digest(sign(value), signed) else None


def form_stamp():
    """Forma ochilgan vaqt (imzolangan). Bot formani juda tez to'ldirsa yoki imzoni soxtalashtirsa - aniqlanadi."""
    return sign(int(time.time()))


def form_age(stamp):
    """Forma necha soniya oldin ochilgan; imzo noto'g'ri bo'lsa None."""
    v = unsign(stamp)
    if v is None or not v.isdigit():
        return None
    return time.time() - int(v)


# ---------- Chastotani cheklash (login_attempts jadvali) ----------
def is_blocked(key):
    r = db.q1("SELECT locked_until FROM login_attempts WHERE key=?", (key,))
    return bool(r and r["locked_until"] > time.time())


def hit_limit(key, limit, window):
    """Hodisani hisoblaydi. Oynada `limit` dan oshsa True (bloklangan)."""
    now = time.time()
    r = db.q1("SELECT * FROM login_attempts WHERE key=?", (key,))
    if r and r["locked_until"] > now:
        return True
    if not r or now - r["first_at"] > window:
        db.ex("INSERT OR REPLACE INTO login_attempts(key, fails, first_at, locked_until) VALUES (?,?,?,0)", (key, 1, now))
        return False
    n = r["fails"] + 1
    blocked = n > limit
    db.ex("UPDATE login_attempts SET fails=?, locked_until=? WHERE key=?", (n, r["first_at"] + window if blocked else 0, key))
    return blocked
