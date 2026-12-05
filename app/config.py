"""Muhit sozlamalari: loyiha ildizidagi .env fayli (namuna: .env.example).

Tartib: haqiqiy muhit o'zgaruvchisi > .env > standart qiymat.
Bazadagi istalgan sozlamani .env orqali qat'iy belgilash mumkin: MOS_SET_<KALIT>, masalan
MOS_SET_BASE_DOMAIN=mcompany.uz. Bunday sozlamani admin paneldan o'zgartirib bo'lmaydi.
"""
import os
import secrets

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SETTING_PREFIX = "MOS_SET_"


def load_env(path):
    """KEY=VALUE qatorlari; # izoh; qo'shtirnoqlar olib tashlanadi. Muhitda bor kalitlar o'zgarmaydi."""
    try:
        with open(path, encoding="utf-8") as fh:
            lines = fh.read().splitlines()
    except OSError:
        return
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, val = line.partition("=")
        key = key.strip()
        if key.startswith("export "):
            key = key[7:].strip()
        val = val.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in "\"'":
            val = val[1:-1]
        elif " #" in val:
            val = val.split(" #", 1)[0].rstrip()
        if key:
            os.environ.setdefault(key, val)


load_env(os.environ.get("MOS_ENV_FILE") or os.path.join(BASE_DIR, ".env"))


def get(key, default=""):
    return os.environ.get(key, default).strip()


def get_bool(key, default=False):
    v = get(key)
    if not v:
        return default
    return v.lower() in ("1", "true", "yes", "on")


def get_int(key, default=0):
    try:
        return int(get(key) or default)
    except ValueError:
        return default


def get_list(key):
    return [x.strip().lower() for x in get(key).split(",") if x.strip()]


def setting_override(key):
    """MOS_SET_<KEY> bo'lsa - uning qiymati, aks holda None."""
    v = os.environ.get(SETTING_PREFIX + key.upper())
    return v.strip() if v is not None else None


_secret = None


def secret_key():
    """Imzolar uchun maxfiy kalit: MOS_SECRET_KEY yoki data/secret.key (birinchi marta yaratiladi, faqat egasi o'qiydi)."""
    global _secret
    if _secret:
        return _secret
    v = get("MOS_SECRET_KEY")
    if len(v) >= 32:
        _secret = v
        return v
    path = os.path.join(BASE_DIR, "data", "secret.key")
    try:
        with open(path, encoding="utf-8") as fh:
            v = fh.read().strip()
    except OSError:
        v = ""
    if len(v) < 32:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        v = secrets.token_urlsafe(48)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(v)
    _secret = v
    return v


# --- Server ---
HOST = get("MOS_HOST", "0.0.0.0")
# 1 = bo'sh bazaga demo ma'lumotlar (demo1234 paroli bilan) yoziladi. Serverda (production) DOIM 0.
DEMO = get_bool("MOS_DEMO", False)
PORT = get_int("MOS_PORT", 8000)
# nginx ortida bo'lsa 1: shunda X-Real-IP / X-Forwarded-Host sarlavhalariga ishoniladi.
TRUST_PROXY = get_bool("MOS_TRUST_PROXY")
# Ruxsat etilgan hostlar (vergul bilan). ".mcompany.uz" - barcha subdomenlar. Bo'sh = hammasi (faqat lokal uchun).
ALLOWED_HOSTS = get_list("MOS_ALLOWED_HOSTS")

# --- Fayl yuklash ---
UPLOAD_MAX_MB = max(1, get_int("MOS_UPLOAD_MAX_MB", 10))   # bitta so'rov va bitta fayl uchun chegara

# --- Ro'yxatdan o'tish ---
ALLOW_REGISTRATION = get_bool("MOS_ALLOW_REGISTRATION", True)
REGISTRATION_DOMAINS = get_list("MOS_REGISTRATION_DOMAINS")   # masalan: mcompany.uz,falco.uz
REGISTRATION_PER_HOUR = max(1, get_int("MOS_REGISTRATION_PER_HOUR", 5))

# --- SEO ---
SITE_URL = get("MOS_SITE_URL").rstrip("/")        # https://os.mcompany.uz
SITE_NAME = get("MOS_SITE_NAME")                  # bo'sh bo'lsa: company_name sozlamasi + " OS"
SITE_DESCRIPTION = get("MOS_SITE_DESCRIPTION")
SITE_IMAGE = get("MOS_SITE_IMAGE", "/static/brand/mos-icon-512.png")
if SITE_IMAGE == "/static/logos/company.png":      # eski .env qiymati -> MOS 2.0 belgisi
    SITE_IMAGE = "/static/brand/mos-icon-512.png"
SECURITY_CONTACT = get("MOS_SECURITY_CONTACT")    # mailto:security@mcompany.uz
