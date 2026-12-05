"""Kichik WSGI freymvork: so'rov, javob, marshrutlar, sessiya, CSRF, subdomen."""
import hashlib
import hmac
import html
import math
import mimetypes
import os
import re
import secrets
from datetime import datetime, timedelta
from http import cookies as http_cookies
from urllib.parse import parse_qs, urlencode, urlsplit

from . import config, db

STATIC_DIR = os.path.join(db.BASE_DIR, "static")
SESSION_COOKIE = "mos_session"


# ---------- Parol ----------
def hash_password(password, salt=None, iterations=260000):
    salt = salt or secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), iterations)
    return f"pbkdf2_sha256${iterations}${salt}${dk.hex()}"


def check_password(password, stored):
    if len(password) > 1024:  # juda uzun parol bilan PBKDF2 ni og'irlashtirishdan himoya
        password = password[:1024]
    try:
        _, iterations, salt, digest = stored.split("$")
        dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), int(iterations))
        return hmac.compare_digest(dk.hex(), digest)
    except Exception:
        return False


# ---------- So'rov / javob ----------
class HTTPError(Exception):
    def __init__(self, status, message=""):
        self.status = status
        self.message = message


class Redirect(Exception):
    def __init__(self, location):
        self.location = location


class Request:
    def __init__(self, environ):
        self.environ = environ
        self.method = environ.get("REQUEST_METHOD", "GET").upper()
        self.path = environ.get("PATH_INFO", "/") or "/"
        self.query = {k: v[-1] for k, v in parse_qs(environ.get("QUERY_STRING", "")).items()}
        # Proksi sarlavhalariga faqat MOS_TRUST_PROXY=1 bo'lsa ishoniladi (aks holda IP ni soxtalashtirib bloklashni chetlab o'tish mumkin)
        fwd_host = environ.get("HTTP_X_FORWARDED_HOST") if config.TRUST_PROXY else None
        self.host = (fwd_host or environ.get("HTTP_HOST") or "localhost").split(",")[0].strip()[:255]
        real_ip = environ.get("HTTP_X_REAL_IP") if config.TRUST_PROXY else None
        self.ip = (real_ip or environ.get("REMOTE_ADDR") or "-").strip()[:64]
        self.cookies = {}
        raw = environ.get("HTTP_COOKIE", "")
        if raw:
            c = http_cookies.SimpleCookie()
            try:
                c.load(raw)
                self.cookies = {k: m.value for k, m in c.items()}
            except http_cookies.CookieError:
                pass
        self.form = {}
        self.form_multi = {}
        self.files = {}          # {maydon: [Upload]} - faqat multipart/form-data
        self.too_large = False
        if self.method == "POST":
            try:
                length = max(0, int(environ.get("CONTENT_LENGTH") or 0))
            except ValueError:
                length = 0
            ctype = environ.get("CONTENT_TYPE", "")
            multipart = ctype.lower().startswith("multipart/form-data")
            limit = config.UPLOAD_MAX_MB * 1024 * 1024 + 256 * 1024 if multipart else 2_000_000
            if length > limit:
                self.too_large = True  # tanasi o'qilmaydi; make_app 413 qaytaradi
            elif multipart:
                self.form_multi, self.files = parse_multipart(ctype, environ["wsgi.input"].read(length))
            else:
                body = environ["wsgi.input"].read(length).decode("utf-8", "replace")
                self.form_multi = parse_qs(body, keep_blank_values=True)
            self.form = {k: v[-1] for k, v in self.form_multi.items()}
        self.user = None
        self.session = None
        self.lang = "uz"
        self.dept_ctx = None  # subdomen orqali tanlangan bo'lim
        self.response_cookies = []

    def f(self, key, default=""):
        return self.form.get(key, default).strip()

    def fi(self, key, default=None):
        """Butun son. Juda katta (SQLite sig'dira olmaydigan) son kelsa - default."""
        return safe_int(self.form.get(key, ""), default)

    def ff(self, key, default=0.0, lo=None, hi=None):
        """Kasr son. inf, nan, 1e400 va [lo, hi] dan tashqaridagi qiymatlar - default."""
        return finite_float(self.form.get(key, "").replace(" ", "").replace(",", "."), default,
                            -MAX_NUMBER if lo is None else lo, MAX_NUMBER if hi is None else hi)


class Upload:
    """Yuklangan fayl: brauzer bergan nom (ishonchsiz) va baytlar."""
    __slots__ = ("filename", "data")

    def __init__(self, filename, data):
        self.filename = filename or ""
        self.data = data or b""


MAX_PARTS = 100


def parse_multipart(ctype, raw):
    """multipart/form-data -> ({maydon: [matn]}, {maydon: [Upload]}). Standart kutubxona (email) bilan."""
    from email import policy
    from email.parser import BytesParser
    fields, files = {}, {}
    if "\r" in ctype or "\n" in ctype:
        return fields, files
    head = b"MIME-Version: 1.0\r\nContent-Type: " + ctype.encode("latin-1", "replace") + b"\r\n\r\n"
    try:
        msg = BytesParser(policy=policy.HTTP).parsebytes(head + raw)
    except Exception:
        return fields, files
    if not msg.is_multipart():
        return fields, files
    for i, part in enumerate(msg.iter_parts()):
        if i >= MAX_PARTS:
            break
        name = part.get_param("name", header="content-disposition")
        if not name:
            continue
        data = part.get_payload(decode=True) or b""
        filename = part.get_filename()
        if filename is not None:
            if filename or data:  # bo'sh <input type=file> e'tiborsiz
                files.setdefault(name, []).append(Upload(filename, data))
        else:
            fields.setdefault(name, []).append(data.decode("utf-8", "replace"))
    return fields, files


class Response:
    def __init__(self, body="", status=200, content_type="text/html; charset=utf-8", headers=None):
        self.body = body if isinstance(body, bytes) else body.encode("utf-8")
        self.status = status
        self.headers = [("Content-Type", content_type)] + (headers or [])


STATUS = {200: "200 OK", 204: "204 No Content", 301: "301 Moved Permanently", 302: "302 Found", 400: "400 Bad Request", 403: "403 Forbidden", 409: "409 Conflict", 413: "413 Payload Too Large",
          404: "404 Not Found", 405: "405 Method Not Allowed", 500: "500 Internal Server Error"}

# Qidiruv tizimlari indekslashi mumkin bo'lgan ochiq sahifalar. Qolganlari - noindex.
INDEXABLE = set()     # MOS 2.0: ochiq yuz yo'q - hech narsa indekslanmaydi


# ---------- Marshrutlar ----------
ROUTES = []
GATES = {}      # fn -> gate(req): False bo'lsa sahifa umuman yo'qdek 404 (usul, Origin, kirish tekshiruvidan OLDIN)


def route(pattern, methods=("GET",), login=True, gate=None):
    rx = re.compile("^" + pattern + "$")

    def deco(fn):
        ROUTES.append((rx, tuple(methods), fn, login))
        if gate:
            GATES[fn] = gate
        return fn
    return deco


# ---------- Yordamchilar ----------
# Pul va boshqa sonlar uchun yuqori chegara (1e15 = 1 kvadrillion). Undan katta qiymat xato deb olinadi.
MAX_NUMBER = 1e15
# SQLite INTEGER 64 bitli; undan katta butun son bazaga yozilmaydi (OverflowError -> 500).
MAX_INT = 2 ** 62


def safe_int(v, default=None):
    try:
        s = str(v).strip()
        if not s or len(s) > 20:
            return default
        n = int(s)
    except (TypeError, ValueError):
        return default
    return n if -MAX_INT < n < MAX_INT else default


def finite_float(v, default=0.0, lo=-MAX_NUMBER, hi=MAX_NUMBER):
    """Matn yoki sonni xavfsiz float ga aylantiradi: inf/nan/juda katta qiymatlar - default."""
    try:
        if v is None or (isinstance(v, str) and (v.strip() == "" or len(v) > 40)):
            return default
        x = float(v)
    except (TypeError, ValueError, OverflowError):
        return default
    return x if math.isfinite(x) and lo <= x <= hi else default


_DATE_RX = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def valid_date(v):
    """YYYY-MM-DD va haqiqiy sana bo'lsa True."""
    if not v or not _DATE_RX.match(v):
        return False
    try:
        datetime.strptime(v, "%Y-%m-%d")
        return True
    except ValueError:
        return False


def safe_url(v):
    """Bo'sh yoki xavfsiz http(s) havola; aks holda None (javascript:, data: va boshqalar rad etiladi)."""
    v = (v or "").strip()
    if not v:
        return ""
    if len(v) > 500 or any(ch.isspace() or ch in "<>\"'`" for ch in v):
        return None
    p = urlsplit(v)
    if p.scheme.lower() not in ("http", "https") or not p.netloc:
        return None
    return v


def esc(v):
    if v is None:
        return ""
    return html.escape(str(v), quote=True)


def qs(**kw):
    return urlencode({k: v for k, v in kw.items() if v not in (None, "")})


def money(v):
    v = finite_float(v or 0, 0.0)
    cur = db.setting("currency", "so'm")
    return f"{v:,.0f}".replace(",", " ") + " " + cur


def hours(v):
    v = finite_float(v or 0, 0.0)
    return f"{v:g}"


def csv_response(header, rows, filename):
    """Excel uchun CSV (UTF-8 BOM). Formula in'ektsiyasidan himoya: =,+,-,@ bilan boshlangan katakka ' qo'shiladi."""
    import csv
    import io

    def cell(v):
        v = "" if v is None else str(v)
        return "'" + v if v[:1] in ("=", "+", "-", "@", "\t", "\r") else v

    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow([cell(h) for h in header])
    for r in rows:
        w.writerow([cell(c) for c in r])
    return Response("\ufeff" + buf.getvalue(), content_type="text/csv; charset=utf-8",
                    headers=[("Content-Disposition", f'attachment; filename="{filename}"')])


# ---------- Sessiya ----------
def create_session(req, user_id, device_id=None):
    db.ex("DELETE FROM sessions WHERE expires_at < ?", (db.now(),))
    token = secrets.token_urlsafe(32)
    csrf = secrets.token_urlsafe(24)
    hours_ = int(db.setting("session_hours", "12") or 12)
    exp = (db.local_now() + timedelta(hours=hours_)).strftime("%Y-%m-%d %H:%M:%S")
    db.ex("INSERT INTO sessions(token, user_id, csrf, expires_at, device_id) VALUES (?,?,?,?,?)", (token, user_id, csrf, exp, device_id))
    set_cookie(req, SESSION_COOKIE, token, max_age=hours_ * 3600)


def destroy_session(req):
    tok = req.cookies.get(SESSION_COOKIE)
    if tok:
        db.ex("DELETE FROM sessions WHERE token=?", (tok,))
    set_cookie(req, SESSION_COOKIE, "", max_age=0)


def set_cookie(req, name, value, max_age=None):
    parts = [f"{name}={value}", "Path=/", "HttpOnly", "SameSite=Lax"]
    dom = db.setting("cookie_domain", "").strip()
    if dom:
        parts.append(f"Domain={dom}")
    if db.setting("secure_cookies", "0") == "1":
        parts.append("Secure")
    if max_age is not None:
        parts.append(f"Max-Age={max_age}")
    req.response_cookies.append(("Set-Cookie", "; ".join(parts)))


PRE_COOKIE = "mos_pre"


def pre_csrf(req):
    """Kirish formasi uchun CSRF (sessiyadan oldin): cookie + yashirin maydon bir xil bo'lishi kerak."""
    tok = req.cookies.get(PRE_COOKIE)
    if not tok or len(tok) < 20:
        tok = secrets.token_urlsafe(24)
        set_cookie(req, PRE_COOKIE, tok, max_age=3600)
    return tok


def check_pre_csrf(req):
    a, b = req.cookies.get(PRE_COOKIE, ""), req.form.get("csrf", "")
    return bool(a) and hmac.compare_digest(a, b)


def load_session(req):
    tok = req.cookies.get(SESSION_COOKIE)
    if not tok:
        return
    s = db.q1("SELECT * FROM sessions WHERE token=?", (tok,))
    if not s or s["expires_at"] < db.now():
        return
    u = db.q1("SELECT * FROM users WHERE id=? AND is_active=1", (s["user_id"],))
    if not u:
        return
    req.session = s
    req.user = u
    req.lang = u["lang"] or "uz"
    # Kirgandan keyingi sahifalardagi (masalan /welcome) ?lang=ru havolasi ham tilni almashtiradi va saqlaydi
    want = (req.query.get("lang") or "") if req.method == "GET" else ""
    if want in ("uz", "ru", "en") and want != req.lang:
        db.ex("UPDATE users SET lang=? WHERE id=?", (want, u["id"]))
        req.lang = want


# ---------- Subdomen ----------
def resolve_department(req):
    """tech.mcompany.uz -> M Tech bo'limi. Lokalda ?d=tech ham ishlaydi."""
    code = req.query.get("d")
    if not code:
        host = req.host.split(":")[0].lower()
        base = db.setting("base_domain", "").lower().strip(".")
        if base and host.endswith("." + base):
            sub = host[: -(len(base) + 1)]
            if sub and sub not in ("www", "app", "os"):
                code = sub
    if code:
        d = db.q1("SELECT * FROM departments WHERE subdomain=? AND is_active=1", (code,))
        if not d:
            raise HTTPError(404, "Department not found")
        req.dept_ctx = d


def dept_url(req, dept, path="/"):
    """Bo'lim sahifasiga havola: subdomen yoqilgan bo'lsa - subdomen, aks holda ?d=."""
    if db.setting("use_subdomains", "0") == "1" and db.setting("base_domain", ""):
        scheme = "https" if db.setting("secure_cookies", "0") == "1" else "http"
        port = ""
        if ":" in req.host:
            port = ":" + req.host.split(":")[1]
        return f"{scheme}://{dept['subdomain']}.{db.setting('base_domain')}{port}{path}"
    sep = "&" if "?" in path else "?"
    return f"{path}{sep}d={dept['subdomain']}"


def site_url(req):
    """Saytning to'liq manzili (canonical, sitemap, Open Graph): MOS_SITE_URL yoki joriy host."""
    if config.SITE_URL:
        return config.SITE_URL
    scheme = "https" if db.setting("secure_cookies", "0") == "1" else "http"
    return f"{scheme}://{req.host}"


def host_allowed(host):
    """MOS_ALLOWED_HOSTS: 'localhost', '.mcompany.uz' (domen va barcha subdomenlari). Bo'sh ro'yxat - hammasi."""
    if not config.ALLOWED_HOSTS:
        return True
    h = host.split(":")[0].lower().rstrip(".")
    for a in config.ALLOWED_HOSTS:
        if a.startswith("."):
            if h == a[1:] or h.endswith(a):
                return True
        elif h == a:
            return True
    return False


def same_origin(req):
    """POST boshqa saytdan kelmaganini tekshiradi (CSRF tokeniga qo'shimcha himoya)."""
    if req.environ.get("HTTP_SEC_FETCH_SITE", "").lower() == "cross-site":
        return False
    origin = req.environ.get("HTTP_ORIGIN", "")
    if origin and origin != "null":
        return urlsplit(origin).netloc.lower() == req.host.lower()
    return True


def main_url(req, path="/"):
    if db.setting("use_subdomains", "0") == "1" and db.setting("base_domain", ""):
        scheme = "https" if db.setting("secure_cookies", "0") == "1" else "http"
        port = ""
        if ":" in req.host:
            port = ":" + req.host.split(":")[1]
        host = db.setting("main_host", "") or db.setting("base_domain")
        return f"{scheme}://{host}{port}{path}"
    return path


def link(req, path):
    """Joriy subdomen kontekstini saqlab qolgan holda ichki havola."""
    if req.dept_ctx is not None and "d=" not in path and req.query.get("d"):
        sep = "&" if "?" in path else "?"
        return f"{path}{sep}d={req.dept_ctx['subdomain']}"
    return path


# ---------- Statik fayllar ----------
def serve_static(path):
    rel = os.path.normpath(path[len("/static/"):]).lstrip("/\\")
    if rel.startswith(".."):
        raise HTTPError(404)
    full = os.path.realpath(os.path.join(STATIC_DIR, rel))
    if not full.startswith(os.path.realpath(STATIC_DIR) + os.sep) or not os.path.isfile(full):
        raise HTTPError(404)
    ctype = mimetypes.guess_type(full)[0] or "application/octet-stream"
    with open(full, "rb") as fh:
        data = fh.read()
    return Response(data, content_type=ctype, headers=[("Cache-Control", "public, max-age=86400")])


# ---------- WSGI ilova ----------
CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
       "font-src 'self'; connect-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'")


def security_headers(static=False, path="", status=200, cache=None, own_csp=False):
    secure = db.setting("secure_cookies", "0") == "1"
    h = [("X-Frame-Options", "DENY"), ("X-Content-Type-Options", "nosniff"), ("Referrer-Policy", "same-origin"),
         ("Permissions-Policy", "camera=(), microphone=(), geolocation=(), payment=(), usb=(), interest-cohort=()"),
         ("Cross-Origin-Opener-Policy", "same-origin"), ("Cross-Origin-Resource-Policy", "same-origin"),
         ("X-Permitted-Cross-Domain-Policies", "none")]
    if not static:
        if not own_csp:  # fayl kabi javoblar o'z (qattiqroq) CSP sini beradi
            h.append(("Content-Security-Policy", CSP + ("; upgrade-insecure-requests" if secure else "")))
        if not cache:
            h.append(("Cache-Control", "no-store"))
        if not (status == 200 and (path in INDEXABLE or path in ("/robots.txt", "/sitemap.xml"))):
            h.append(("X-Robots-Tag", "noindex, nofollow"))
    if secure:
        h.append(("Strict-Transport-Security", "max-age=63072000; includeSubDomains"))
    return h


def make_app(error_page):
    def app(environ, start_response):
        req = Request(environ)
        if not host_allowed(req.host):
            start_response(STATUS[400], [("Content-Type", "text/plain; charset=utf-8")] + security_headers())
            return [b"Bad Request"]
        try:
            if req.path.startswith("/static/"):
                resp = serve_static(req.path)
            else:
                load_session(req)
                if req.too_large:
                    raise HTTPError(413)
                resolve_department(req)
                resp = dispatch(req)
        except Redirect as r:
            resp = Response("", 302, headers=[("Location", r.location)])
        except HTTPError as e:
            resp = error_page(req, e.status, e.message)
        except Exception:
            import traceback
            traceback.print_exc()
            resp = error_page(req, 500, "")
        # So'rov oxirida ochiq tranzaksiya qolmasin (aks holda boshqa oqimlar "database is locked" oladi)
        conn = db.get()
        if conn.in_transaction:
            conn.rollback()
        has_cache = any(k == "Cache-Control" for k, _ in resp.headers)
        own_csp = any(k == "Content-Security-Policy" for k, _ in resp.headers)
        headers = resp.headers + req.response_cookies + security_headers(
            req.path.startswith("/static/"), req.path, resp.status, has_cache, own_csp)
        start_response(STATUS.get(resp.status, f"{resp.status} X"), headers)
        return [b""] if req.method == "HEAD" else [resp.body]
    return app


def dispatch(req):
    for rx, methods, fn, login in ROUTES:
        m = rx.match(req.path)
        if not m:
            continue
        if fn in GATES and not GATES[fn](req):
            raise HTTPError(404)
        # HEAD = GET, faqat javob tanasisiz (kuzatuv xizmatlari, havola ko'rinishlari)
        if req.method not in methods and not (req.method == "HEAD" and "GET" in methods):
            raise HTTPError(405)
        if req.method == "POST" and not same_origin(req):
            raise HTTPError(403, "Origin")
        if login and req.user is None:
            nxt = req.path + ("?" + req.environ.get("QUERY_STRING") if req.environ.get("QUERY_STRING") else "")
            raise Redirect("/login?" + qs(next=nxt))
        if req.method == "POST" and login:
            if not hmac.compare_digest(req.form.get("csrf", ""), req.session["csrf"]):
                raise HTTPError(403, "CSRF")
        if login and req.user is not None:
            from . import views_mos
            views_mos.guard(req)      # MOS 2.0: birinchi kirishda onboarding tugamaguncha boshqa sahifa ochilmaydi
        result = fn(req, **m.groupdict())
        if isinstance(result, Response):
            return result
        return Response(result)
    raise HTTPError(404)
