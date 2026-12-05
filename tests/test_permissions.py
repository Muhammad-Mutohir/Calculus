"""Ruxsatlar testi.

Ishga tushirish:   python3 -m unittest tests.test_permissions -v
Hisobot yaratish:  python3 -m tests.test_permissions   (docs/PERMISSION_TEST.md yoziladi)
"""
import html
import io
import json
import os
import re
import sys
import tempfile
import time
import html as html_mod
import unittest
from datetime import date, timedelta
from urllib.parse import urlencode

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
# Dasturchining shaxsiy .env fayli testlarga ta'sir qilmasin
os.environ["MOS_ENV_FILE"] = os.devnull
os.environ["MOS_SECRET_KEY"] = "test-secret-key-0123456789abcdefghijklmnopqrstuvwxyz"

from app import db  # noqa: E402

_TMP = tempfile.mkdtemp()
db.set_path(os.path.join(_TMP, "test.sqlite3"))

from app import application, seed  # noqa: E402

seed.run()


class Client:
    """Brauzersiz WSGI mijoz."""

    def __init__(self, email=None, host="localhost", onboard=True):
        self.cookies = {}
        self.host = host
        if email:
            if onboard:
                db.ex("""UPDATE users SET onboarding_done_at=COALESCE(onboarding_done_at, ?), rules_accepted_at=COALESCE(rules_accepted_at, ?),
                         rules_version=?, tg_password_confirmed_at=COALESCE(tg_password_confirmed_at, ?) WHERE lower(email)=lower(?)""",
                      (db.now(), db.now(), db.setting("rules_version", "2.0"), db.now(), email))
            self.get("/login")
            st, _, _ = self.post("/login", {"email": email, "password": seed.DEMO_PASSWORD, "csrf": self.cookies.get("mos_pre", "")}, csrf=False)
            assert st == 302, f"login failed for {email}"

    def request(self, method, path, data=None, host=None, raw=None, ctype=None):
        path, _, query = path.partition("?")
        body = raw if raw is not None else urlencode(data or {}, doseq=True).encode()
        env = {"REQUEST_METHOD": method, "PATH_INFO": path, "QUERY_STRING": query, "HTTP_HOST": host or self.host,
               "REMOTE_ADDR": getattr(self, "ip", "127.0.0.1"),
               "wsgi.input": io.BytesIO(body), "CONTENT_LENGTH": str(len(body)),
               "HTTP_COOKIE": "; ".join(f"{k}={v}" for k, v in self.cookies.items())}
        if ctype:
            env["CONTENT_TYPE"] = ctype
        env.update(getattr(self, "extra", {}))
        out = {}

        def start(status, headers):
            out["status"] = int(status.split()[0])
            out["headers"] = headers

        self.last_body = b"".join(application(env, start))
        html = self.last_body.decode("utf-8", "replace")
        for k, v in out["headers"]:
            if k == "Set-Cookie":
                name, _, rest = v.partition("=")
                val = rest.split(";")[0]
                if "Max-Age=0" in v:
                    self.cookies.pop(name, None)
                else:
                    self.cookies[name] = val
        loc = dict(out["headers"]).get("Location", "")
        self.last_headers = dict(out["headers"])
        return out["status"], html, loc

    def get(self, path, host=None):
        return self.request("GET", path, host=host)

    def csrf(self):
        tok = self.cookies.get("mos_session")
        return db.q1("SELECT csrf FROM sessions WHERE token=?", (tok,))["csrf"]

    def post(self, path, data, csrf=True):
        data = dict(data)
        if csrf:
            data["csrf"] = self.csrf()
        return self.request("POST", path, data)

    def post_files(self, path, fields, files):
        """multipart/form-data: files = [(maydon, fayl nomi, baytlar), ...]"""
        fields = {**fields, "csrf": self.csrf()}
        b = "----mostestboundary7MA4YWxk"
        parts = []
        for k, v in fields.items():
            for x in (v if isinstance(v, list) else [v]):
                parts.append(f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{x}\r\n'.encode())
        for name, fn, data in files:
            parts.append(f'--{b}\r\nContent-Disposition: form-data; name="{name}"; filename="{fn}"\r\n'
                         f'Content-Type: application/octet-stream\r\n\r\n'.encode() + data + b"\r\n")
        return self.request("POST", path, raw=b"".join(parts) + f"--{b}--\r\n".encode(), ctype=f"multipart/form-data; boundary={b}")


PNG = b"\x89PNG\r\n\x1a\n" + bytes(range(256)) + b"\r\n\r\n--x\r\n\x00\xff"   # ikkilik baytlar (chegara belgilariga o'xshash ham)
PDF = b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n1 0 obj\n<<>>\nendobj\n%%EOF\n"


def uid(email):
    return db.q1("SELECT id FROM users WHERE email=?", (email,))["id"]



def goal():
    """Testlar uchun maqsad: birinchi o'rin (seat) north-star'i."""
    r = db.q1("SELECT id FROM seats ORDER BY id LIMIT 1")
    return f"seat:{r['id']}" if r else ""

def did(code):
    return db.q1("SELECT id FROM departments WHERE code=?", (code,))["id"]


def future(days):
    from datetime import date, timedelta
    return (date.fromisoformat(db.today()) + timedelta(days=days)).isoformat()


def RQ_DUE(days=3):
    from datetime import timedelta
    return (db.local_now() + timedelta(days=days)).strftime("%Y-%m-%dT18:00")


def perms_founder():
    from app import perms
    return perms.founder_id()


def money_str(v):
    return f"{v:,.0f}".replace(",", " ")


USERS = {
    "admin": "admin@mcompany.uz",
    "executive": "ceo@mcompany.uz",
    "head": "jasur@mcompany.uz",       # M Tech boshlig'i
    "member": "bekzod@mcompany.uz",    # M Tech xodimi (+ Media 2-bo'lim)
}


class HourlyCostTest(unittest.TestCase):
    """Xodim boshqa xodimning HourlyCost'ini o'qiy olmaydi."""

    def setUp(self):
        self.c = Client(USERS["member"])
        self.other = uid("otabek@mcompany.uz")           # hamkasb, M Tech
        self.other_cost = money_str(110000)
        self.own_cost = money_str(90000)

    def test_profile_hides_other_cost(self):
        st, html, _ = self.c.get(f"/users/{self.other}")
        self.assertEqual(st, 200)
        self.assertNotIn(self.other_cost, html)
        self.assertNotIn("Pasport", html)                  # maxfiy ma'lumotlar bloki yo'q

    def test_profile_shows_own_cost(self):
        st, html, _ = self.c.get(f"/users/{uid(USERS['member'])}")
        self.assertIn(self.own_cost, html)

    def test_people_list_hides_costs(self):
        st, html, _ = self.c.get("/users")
        for email, cost in [("otabek", 110000), ("jasur", 180000), ("madina", 80000), ("dilnoza", 160000)]:
            self.assertNotIn(money_str(cost) + " so'm", html, email)

    def test_department_page_hides_costs(self):
        st, html, _ = self.c.get(f"/departments/{did('tech')}")
        self.assertEqual(st, 200)
        self.assertNotIn(self.other_cost, html)
        self.assertNotIn(money_str(180000), html)

    def test_reports_only_own(self):
        st, html, _ = self.c.get("/reports")
        self.assertNotIn("Otabek", html)
        self.assertNotIn(money_str(6 * 110000), html)

    def test_venture_hides_budget_and_costs(self):
        st, html, _ = self.c.get("/ventures/1")
        self.assertEqual(st, 200)
        self.assertNotIn(money_str(150_000_000), html)

    def test_cannot_edit_user(self):
        st, _, _ = self.c.get(f"/users/{self.other}/edit")
        self.assertEqual(st, 403)

    def test_head_sees_own_dept_cost_but_not_other_dept(self):
        h = Client(USERS["head"])
        _, html, _ = h.get(f"/users/{self.other}")
        self.assertIn(self.other_cost, html)                      # o'z bo'limi a'zosi
        st, html, _ = h.get(f"/users/{uid('madina@mcompany.uz')}")   # Media xodimi: asosiy profil ko'rinadi, oylik - yo'q
        self.assertEqual(st, 200)
        self.assertNotIn(money_str(80000), html)
        self.assertNotIn("Oylik va xarajat", html)


class HeadIsolationTest(unittest.TestCase):
    """Bo'lim boshlig'i boshqa bo'limlarni o'qiy olmaydi."""

    def setUp(self):
        self.c = Client(USERS["head"])

    def test_other_department_page_forbidden(self):
        for code in ("media", "marketing", "sales", "finance", "operations", "hr", "culture", "academy"):
            st, _, _ = self.c.get(f"/departments/{did(code)}")
            self.assertEqual(st, 403, code)

    def test_other_department_subdomain_forbidden(self):
        db.ex("UPDATE settings SET value='mcompany.uz' WHERE key='base_domain'")
        st, _, _ = self.c.get("/", host="media.mcompany.uz")
        self.assertEqual(st, 403)
        st, html, _ = self.c.get("/", host="tech.mcompany.uz")
        self.assertEqual(st, 200)
        self.assertIn("M Tech", html)

    def test_department_list_only_own(self):
        _, html, _ = self.c.get("/departments")
        self.assertIn("M Tech", html)
        for name in ("Media</b>", "Finance</b>", "Marketing</b>"):
            self.assertNotIn(name, html)

    def test_tasks_of_other_departments_hidden(self):
        _, html, _ = self.c.get("/tasks/all")
        self.assertNotIn("Instagram kontent rejasi", html)
        self.assertNotIn("Oylik xarajatlar hisoboti", html)
        self.assertIn("Falco OS: rollar", html)

    def test_people_of_other_departments_hidden(self):
        # Inner Circle: hamma a'zo ko'rinadi (aloqa - hammaga), oylik va maxfiy ma'lumot - yo'q
        _, html, _ = self.c.get("/users")
        self.assertIn("Otabek", html)
        self.assertIn("Madina Qodirova", html)
        self.assertNotIn(money_str(80000), html)

    def test_unrelated_request_forbidden(self):
        r = db.q1("SELECT id FROM requests WHERE from_department_id=? AND to_department_id=?", (did("marketing"), did("finance")))
        st, _, _ = self.c.get(f"/requests/{r['id']}")
        self.assertEqual(st, 403)

    def test_reports_only_own_department(self):
        _, html, _ = self.c.get("/reports")
        self.assertIn("M Tech", html)
        body = re.sub(r"<aside.*?</aside>|<header.*?</header>", "", html, flags=re.S)
        for other in ("Finance", "Shahzod", "Madina", "Malika"):
            self.assertNotIn(other, body)

    def test_venture_cost_only_own_department(self):
        _, html, _ = self.c.get("/ventures/1")
        body = re.sub(r"<aside.*?</aside>|<header.*?</header>", "", html, flags=re.S)
        self.assertNotIn(money_str(150_000_000), body)          # umumiy byudjet yashirin
        self.assertNotIn(money_str(4 * 80000), body)            # Media xarajatlari yashirin

    def test_cannot_accept_request_of_other_department(self):
        r = db.q1("SELECT * FROM requests WHERE from_department_id=? AND to_department_id=?", (did("marketing"), did("tech")))
        # bu ariza M Tech'ga keldi - Jasur qabul qila oladi; teskarisini tekshiramiz:
        m = Client("dilnoza@mcompany.uz")
        st, _, _ = m.post(f"/requests/{r['id']}/action", {"action": "accept", "assignee": uid("madina@mcompany.uz")})
        self.assertEqual(st, 403)


class RequestFlowTest(unittest.TestCase):
    """2.45 Messenger v2: M Tech xodimi Media'dan so'raydi -> boshliq qabul qilib tayinlaydi -> ijrochi bajaradi -> so'rovchi tasdiqlaydi."""

    def _new(self, c, title, frm="tech", to="media", **kw):
        data = {"from": did(frm), "to": did(to), "title": title, "need": "Batafsil: nima kerak va nega muhim", "done_when": "Fayl yuborilsa tayyor",
                "due": RQ_DUE()}
        data.update(kw)
        return c.post("/requests/new", data)

    def test_full_flow(self):
        bek, dil, mad, jas = (Client(USERS["member"]), Client("dilnoza@mcompany.uz"), Client("madina@mcompany.uz"), Client(USERS["head"]))
        st, _, loc = self._new(bek, "Test: banner kerak 1080x1080")
        self.assertEqual(st, 302)
        self.assertIn("view=sent", loc)
        rid = int(re.search(r"hl=(\d+)", loc).group(1))
        r = db.q1("SELECT * FROM requests WHERE id=?", (rid,))
        self.assertEqual((r["status"], r["waiting_on_user_id"]), ("new", uid("dilnoza@mcompany.uz")))
        self.assertTrue(r["number"].startswith("MEDI-"))
        self.assertTrue(db.q1("SELECT id FROM notifications WHERE user_id=? AND link=?", (uid("dilnoza@mcompany.uz"), f"/requests/{rid}")))
        self.assertIn(r["number"], dil.get("/requests")[1])                                       # boshliq: Mendan kutilmoqda -> Tayinlash
        self.assertIn(r["number"], bek.get("/requests?view=sent")[1])
        # So'rovchi va oddiy xodim qabul qila olmaydi (409); boshqa bo'lim xodimi ijrochi bo'lmaydi
        self.assertEqual(bek.post(f"/requests/{rid}/action", {"action": "assign", "assignee": uid("madina@mcompany.uz")})[0], 409)
        self.assertEqual(mad.post(f"/requests/{rid}/action", {"action": "assign", "assignee": uid("madina@mcompany.uz")})[0], 409)
        _, _, loc = dil.post(f"/requests/{rid}/action", {"action": "assign", "assignee": uid("otabek@mcompany.uz")})
        self.assertIn("err=rq.err_assignee", loc)
        _, _, loc = dil.post(f"/requests/{rid}/action", {"action": "assign", "assignee": ""})       # ijrochisiz qabul yo'q
        self.assertIn("err=rq.err_assignee", loc)
        self.assertEqual(dil.post(f"/requests/{rid}/action", {"action": "assign", "assignee": uid("madina@mcompany.uz")})[0], 302)
        r = db.q1("SELECT * FROM requests WHERE id=?", (rid,))
        self.assertEqual((r["status"], r["assignee_id"], r["waiting_on_user_id"]), ("in_progress", uid("madina@mcompany.uz"), uid("madina@mcompany.uz")))
        self.assertEqual(db.q1("SELECT department_id FROM tasks WHERE id=?", (r["task_id"],))["department_id"], did("media"))
        # Natijasiz "bajarildi" yo'q
        _, _, loc = mad.post(f"/requests/{rid}/action", {"action": "done", "note": "ok"})
        self.assertIn("err=rq.err_note", loc)
        self.assertEqual(mad.post(f"/requests/{rid}/action", {"action": "comment", "body": "Tayyorlayapman"})[0], 302)
        mad.post(f"/requests/{rid}/action", {"action": "done", "note": "Banner tayyor, Drive papkasida"})
        r = db.q1("SELECT * FROM requests WHERE id=?", (rid,))
        self.assertEqual((r["status"], r["waiting_on_user_id"]), ("done", uid(USERS["member"])))
        # Ijrochi o'zi tasdiqlay olmaydi; so'rovchi qaytaradi (sabab bilan), keyin tasdiqlaydi
        self.assertEqual(mad.post(f"/requests/{rid}/action", {"action": "confirm"})[0], 409)
        _, _, loc = bek.post(f"/requests/{rid}/action", {"action": "sendback", "reason": "yo'q"})
        self.assertIn("err=rq.err_reason", loc)
        bek.post(f"/requests/{rid}/action", {"action": "sendback", "reason": "O'lchami noto'g'ri, 1080 kerak"})
        self.assertEqual(db.q1("SELECT status FROM requests WHERE id=?", (rid,))["status"], "in_progress")
        mad.post(f"/requests/{rid}/action", {"action": "done", "note": "O'lcham to'g'rilandi, qayta yuklandi"})
        self.assertEqual(bek.post(f"/requests/{rid}/action", {"action": "confirm"})[0], 302)
        r = db.q1("SELECT * FROM requests WHERE id=?", (rid,))
        self.assertEqual((r["status"], r["waiting_on_user_id"]), ("closed", None))
        self.assertEqual(db.q1("SELECT status FROM tasks WHERE id=?", (r["task_id"],))["status"], "done")
        self.assertNotIn(r["number"], bek.get("/requests")[1].split('class="rq-bar"')[1])         # hech kimning To do'sida yo'q
        self.assertEqual(jas.get(f"/requests/{rid}")[0], 302)                                     # chiquvchi bo'lim boshlig'i - ochiladi
        types = [e["type"] for e in db.q("SELECT type FROM request_events WHERE request_id=? ORDER BY id", (rid,))]
        self.assertEqual(types, ["created", "assigned", "note", "marked_done", "sent_back", "marked_done", "confirmed"])
        # Ruxsat etilmagan o'tish - 409 (yopilganni qayta yopish)
        self.assertEqual(bek.post(f"/requests/{rid}/action", {"action": "confirm"})[0], 409)
        self.assertEqual(bek.post(f"/requests/{rid}/action", {"action": "start"})[0], 409)

    def test_rules_reject_cancel_urgent_and_views(self):
        bek, dil = Client(USERS["member"]), Client("dilnoza@mcompany.uz")
        _, html, _ = self._new(bek, "what")                                                       # 15 belgidan kam - yo'q
        self.assertIn("rq-ferr", html)
        self.assertIsNone(db.q1("SELECT id FROM requests WHERE title='what'"))
        _, html, _ = self._new(bek, "Juda erta muddat test", due=db.local_now().strftime("%Y-%m-%dT%H:%M"))
        self.assertIsNone(db.q1("SELECT id FROM requests WHERE title='Juda erta muddat test'"))
        db.ex("UPDATE requests SET urgent=0 WHERE requester_id=?", (uid(USERS["member"]),))
        for i in (1, 2, 3):
            self._new(bek, f"Shoshilinch so'rov raqam {i}", urgent="1", urgent_reason="Mijoz ertaga keladi")
        self.assertEqual(db.q1("SELECT COUNT(*) c FROM requests WHERE title LIKE 'Shoshilinch so''rov raqam %'")["c"], 2)   # 3-si yo'q
        r = db.q1("SELECT * FROM requests WHERE title=?", ("Shoshilinch so'rov raqam 1",))
        _, _, loc = dil.post(f"/requests/{r['id']}/action", {"action": "reject", "reason": "qisqa"})
        self.assertIn("err=rq.err_reason", loc)
        dil.post(f"/requests/{r['id']}/action", {"action": "reject", "reason": "Bu hafta hamma montajda band"})
        self.assertEqual(db.q1("SELECT status, close_reason FROM requests WHERE id=?", (r["id"],))["status"], "rejected")
        r2 = db.q1("SELECT * FROM requests WHERE title=?", ("Shoshilinch so'rov raqam 2",))
        bek.post(f"/requests/{r2['id']}/action", {"action": "cancel", "reason": "Kerak bo'lmay qoldi, rahmat"})
        self.assertEqual(db.q1("SELECT status FROM requests WHERE id=?", (r2["id"],))["status"], "cancelled")
        # Ko'rinishlar: oddiy xodimda Bo'limim / Barchasi yo'q (403)
        self.assertEqual(bek.get("/requests?view=dept")[0], 403)
        self.assertEqual(bek.get("/requests?view=all")[0], 403)
        self.assertEqual(dil.get("/requests?view=dept")[0], 200)
        self.assertEqual(Client(USERS["executive"]).get("/requests?view=all")[0], 200)
        _, html, _ = bek.get("/requests?view=sent&state=closed")
        self.assertIn(r["number"], html)
        _, html, _ = bek.get("/requests?view=sent&state=closed&q=" + r["number"])
        self.assertIn(r["number"], html)
        self.assertNotIn(r2["number"], html)
        # Nishon = To do qatorlari soni
        from app import rq2
        dl = db.q1("SELECT * FROM users WHERE email='dilnoza@mcompany.uz'")
        n = rq2.todo_count(dl)
        _, html, _ = dil.get("/requests")
        self.assertEqual(len(re.findall(r'<tr', html.split('class="rq-bar"')[1])) - html.split('class="rq-bar"')[1].count("<thead"), n)

    def test_timers_escalate_once_and_autoclose(self):
        from app import reminders, rq2
        bek, dil = Client(USERS["member"]), Client("dilnoza@mcompany.uz")
        _, _, loc = self._new(bek, "Taymer sinovi uchun so'rov")
        rid = int(re.search(r"hl=(\d+)", loc).group(1))
        db.ex("UPDATE requests SET created_at='2020-01-01 09:00:00' WHERE id=?", (rid,))
        db.ex("UPDATE migrations SET applied_at='2020-01-01 09:00:00' WHERE key='requests_v2'")
        reminders.run_request_sla()
        self.assertEqual(db.q1("SELECT escalation_level FROM requests WHERE id=?", (rid,))["escalation_level"], 2)
        n = db.q1("SELECT COUNT(*) c FROM request_events WHERE request_id=? AND type='escalated'", (rid,))["c"]
        reminders.run_request_sla()                                                               # qayta ishga tushsa - takrorlanmaydi
        self.assertEqual(db.q1("SELECT COUNT(*) c FROM request_events WHERE request_id=? AND type='escalated'", (rid,))["c"], n)
        fid = perms_founder()
        self.assertFalse(db.q1("SELECT 1 FROM notifications WHERE user_id=? AND link=? AND text LIKE ?", (fid, f"/requests/{rid}", "%Eskalatsiya%")))
        dil.post(f"/requests/{rid}/action", {"action": "assign", "assignee": uid("madina@mcompany.uz")})
        Client("madina@mcompany.uz").post(f"/requests/{rid}/action", {"action": "done", "note": "Hammasi tayyor bo'ldi"})
        db.ex("UPDATE requests SET done_at='2020-01-01 09:00:00' WHERE id=?", (rid,))
        rq2.run_timers()
        r = db.q1("SELECT * FROM requests WHERE id=?", (rid,))
        self.assertEqual((r["status"], r["auto_closed"]), ("closed", 1))

    def test_second_department_member_can_request_from_it(self):
        """Bekzod 2-bo'lim sifatida Media'da ham ishlaydi - Media nomidan so'rov yubora oladi."""
        bek = Client(USERS["member"])
        self.assertEqual(bek.get(f"/departments/{did('media')}")[0], 200)
        st, _, _ = self._new(bek, "Post kerak Media nomidan", frm="media", to="marketing")
        self.assertEqual(st, 302)
        st, _, _ = self._new(bek, "Finance nomidan so'rov X", frm="finance", to="marketing")     # a'zo emas - yo'q
        self.assertEqual(st, 403)
        self.assertIsNone(db.q1("SELECT id FROM requests WHERE title='Finance nomidan so''rov X'"))

    def test_csrf_required(self):
        bek = Client(USERS["member"])
        st, _, _ = bek.post("/requests/new", {"from": did("tech"), "to": did("media"), "title": "x", "priority": "normal"}, csrf=False)
        self.assertEqual(st, 403)


class DeptSystemsSSOTest(unittest.TestCase):
    """Bo'lim tizimi (Falco OS) faqat o'sha bo'lim a'zolariga bitta kirish bilan ochiladi."""

    def setUp(self):
        self.app = db.q1("SELECT * FROM dept_apps WHERE code='falco-os'")

    def _open(self, email):
        return Client(email).get(f"/apps/{self.app['id']}/open")

    def test_falco_member_gets_signed_token(self):
        from urllib.parse import parse_qs, urlparse
        from app import sso
        st, _, loc = self._open("javohir@mcompany.uz")
        self.assertEqual(st, 302)
        self.assertTrue(loc.startswith("https://os.falco.uz/sso?token="))
        tok = parse_qs(urlparse(loc).query)["token"][0]
        data = sso.verify_token(self.app["sso_secret"], tok, "falco-os")
        self.assertEqual((data["sub"], data["dept"], data["dept_role"]), ("javohir@mcompany.uz", "falco", "member"))
        self.assertLessEqual(data["exp"] - data["iat"], 60)
        with self.assertRaises(ValueError):
            sso.verify_token("wrong-secret", tok, "falco-os")
        with self.assertRaises(ValueError):
            sso.verify_token(self.app["sso_secret"], tok, "other-app")

    def test_falco_head_role_passed(self):
        from urllib.parse import parse_qs, urlparse
        from app import sso
        _, _, loc = self._open("sevara@mcompany.uz")
        data = sso.verify_token(self.app["sso_secret"], parse_qs(urlparse(loc).query)["token"][0], "falco-os")
        self.assertEqual(data["dept_role"], "head")

    def test_other_department_cannot_open(self):
        for email in ("bekzod@mcompany.uz", "jasur@mcompany.uz", "madina@mcompany.uz"):
            st, _, _ = self._open(email)
            self.assertEqual(st, 403, email)

    def test_expired_token_rejected(self):
        from app import sso
        tok = sso.make_token(self.app["sso_secret"], {"aud": "falco-os", "sub": "x"}, ttl=-1)
        with self.assertRaises(ValueError):
            sso.verify_token(self.app["sso_secret"], tok, "falco-os")

    def test_systems_page_shows_only_own(self):
        _, html, _ = Client("bekzod@mcompany.uz").get("/apps")
        tiles = re.findall(r'<div class="am"><b>(.*?)</b>', html)
        self.assertEqual(sorted(tiles), ["M Tech OS", "Media OS"])          # o'z 2 ta bo'limi
        _, html, _ = Client("javohir@mcompany.uz").get("/apps")
        self.assertEqual(sorted(re.findall(r'<div class="am"><b>(.*?)</b>', html)), ["Falco OS", "Marketing OS"])

    def test_every_department_has_a_system(self):
        # M Shield va M Venture (2.16, Madinai Fozila) - hali o'z tizimi yo'q yangi bo'limlar
        n = db.q1("SELECT COUNT(*) c FROM departments d WHERE d.unit_type NOT IN ('office','reserve') AND d.code NOT IN ('shield','venture') AND NOT EXISTS (SELECT 1 FROM dept_apps a WHERE a.department_id=d.id)")["c"]
        self.assertEqual(n, 0)

    def test_internal_system_opens_department_workspace(self):
        a = db.q1("SELECT * FROM dept_apps WHERE code='media-os'")
        st, _, loc = Client("madina@mcompany.uz").get(f"/apps/{a['id']}/open")
        self.assertEqual((st, loc), (302, "/?d=media"))
        st, _, _ = Client("jasur@mcompany.uz").get(f"/apps/{a['id']}/open")
        self.assertEqual(st, 403)

    def test_secret_visible_only_to_admin(self):
        for email in ("ceo@mcompany.uz", "sevara@mcompany.uz"):
            st, html, _ = Client(email).get(f"/admin/apps/{self.app['id']}/edit")
            self.assertEqual(st, 403)
        _, html, _ = Client("admin@mcompany.uz").get(f"/admin/apps/{self.app['id']}/edit")
        self.assertIn(self.app["sso_secret"], html)


class OwnDepartmentOnlyTest(unittest.TestCase):
    """Bo'limlar hammaga ko'rinmaydi: xodim va boshliq faqat o'z bo'limi(lari)da ishlaydi."""

    @classmethod
    def setUpClass(cls):
        from app.web import hash_password
        if not db.q1("SELECT id FROM users WHERE email='hrtest@mcompany.uz'"):
            uid_ = db.ex("INSERT INTO users(full_name, email, role, hourly_cost, password_hash, created_at) VALUES (?,?,?,?,?,?)",
                         ("HR Xodim", "hrtest@mcompany.uz", "member", 50000, hash_password(seed.DEMO_PASSWORD), db.now()))
            db.ex("INSERT INTO memberships(user_id, department_id, is_primary) VALUES (?,?,1)", (uid_, did("hr")))

    def _all_dept_names(self):
        return {r["name"] for r in db.q("SELECT name FROM departments")}

    def test_department_lists_and_switcher_show_only_own(self):
        for email, own in [("hrtest@mcompany.uz", {"HR"}), ("madina@mcompany.uz", {"M Media"}),
                           ("bekzod@mcompany.uz", {"M Tech", "M Media"}), ("jasur@mcompany.uz", {"M Tech"})]:
            c = Client(email)
            _, html, _ = c.get("/departments")
            shown = set(re.findall(r'<div class="dm"><b>(.*?)</b>', html))
            self.assertEqual(shown, own, email)
            self.assertIn('<div class="sw"></div>', html, email)   # sarlavhada bo'limlar qatori yo'q
            for other in self._all_dept_names() - own:
                st, _, _ = c.get(f"/departments/{db.q1('SELECT id FROM departments WHERE name=?', (other,))['id']}")
                self.assertEqual(st, 403, f"{email} -> {other}")

    def test_colleague_second_department_hidden(self):
        # Madina (Media) Bekzod'ni ko'radi, lekin uning M Tech bo'limini emas
        _, html, _ = Client("madina@mcompany.uz").get("/users")
        # Inner Circle qoidasi: bo'lim hammaga ko'rinadi, aloqa ma'lumotlari - faqat hamkasblarga
        row = re.search(r'Bekzod Yusupov.*?class="ic-ct"', html, re.S).group(0)
        self.assertIn("M Media", row)                                  # ikkinchi bo'lim: "+ M Media"
        _, html, _ = Client("nilufar@mcompany.uz").get(f"/users/{uid('bekzod@mcompany.uz')}")
        self.assertNotIn("Oylik va xarajat", html)                     # boshqa bo'lim: oylik yo'q
        _, html, _ = Client("hrtest@mcompany.uz").get(f"/users/{uid('bekzod@mcompany.uz')}")
        self.assertIn("Oylik va xarajat", html)                        # M Culture/HR - oylikni ko'radi

    def test_unrelated_department_sees_no_ventures_or_systems(self):
        c = Client("hrtest@mcompany.uz")
        _, html, _ = c.get("/ventures")
        self.assertNotIn("Falco Mini App", html)
        self.assertEqual(c.get("/ventures/1")[0], 403)
        _, html, _ = c.get("/apps")
        self.assertEqual(re.findall(r'<div class="am"><b>(.*?)</b>', html), ["HR OS"])
        _, html, _ = c.get("/tasks/all")
        self.assertEqual(re.findall(r'class="kc"', html), [])
        _, html, _ = c.get("/tasks")
        self.assertNotIn("Falco Tasks", html)

    def test_admin_and_executive_see_all(self):
        # Zaxira (yashirin) birlik faqat adminga ko'rinadi
        for email, sql in (("admin@mcompany.uz", "SELECT COUNT(*) c FROM departments"),
                           ("ceo@mcompany.uz", "SELECT COUNT(*) c FROM departments WHERE is_hidden=0")):
            _, html, _ = Client(email).get("/departments")
            self.assertEqual(len(re.findall(r'<div class="dm"><b>', html)), db.q1(sql)["c"])


class SecurityTest(unittest.TestCase):
    """Xavfsizlik: sarlavhalar, CSRF, parol tanlashdan himoya, XSS, CSV, yo'l aylanishi."""

    def test_security_headers(self):
        c = Client(USERS["member"])
        env_headers = {}
        from app import application
        import io as _io
        env = {"REQUEST_METHOD": "GET", "PATH_INFO": "/", "QUERY_STRING": "", "HTTP_HOST": "localhost", "wsgi.input": _io.BytesIO(b""),
               "CONTENT_LENGTH": "0", "HTTP_COOKIE": "; ".join(f"{k}={v}" for k, v in c.cookies.items())}
        application(env, lambda st, h: env_headers.update(dict(h)))
        self.assertIn("script-src 'self'", env_headers["Content-Security-Policy"])
        self.assertEqual(env_headers["X-Frame-Options"], "DENY")
        self.assertEqual(env_headers["Cache-Control"], "no-store")
        _, html, _ = c.get("/")
        self.assertNotRegex(html, r"on(click|change|submit)=")

    def test_login_requires_csrf(self):
        c = Client()
        st, html, _ = c.post("/login", {"email": "admin@mcompany.uz", "password": seed.DEMO_PASSWORD}, csrf=False)
        self.assertEqual(st, 200)
        self.assertNotIn("mos_session", c.cookies)

    def test_bruteforce_lockout(self):
        c = Client()
        c.ip = "10.9.9.9"
        c.get("/login")
        for _ in range(5):
            c.post("/login", {"email": "kamola@mcompany.uz", "password": "wrong", "csrf": c.cookies["mos_pre"]}, csrf=False)
        st, html, _ = c.post("/login", {"email": "kamola@mcompany.uz", "password": seed.DEMO_PASSWORD, "csrf": c.cookies["mos_pre"]}, csrf=False)
        self.assertEqual(st, 200)                       # to'g'ri parol ham 15 daqiqa qabul qilinmaydi
        self.assertNotIn("mos_session", c.cookies)
        db.ex("DELETE FROM login_attempts")

    def test_open_redirect_blocked(self):
        c = Client()
        c.get("/login")
        st, _, loc = c.post("/login", {"email": "admin@mcompany.uz", "password": seed.DEMO_PASSWORD, "csrf": c.cookies["mos_pre"],
                                       "next": "//evil.com/x"}, csrf=False)
        self.assertEqual((st, loc), (302, "/welcome?next=%2F"))
        self.assertIn('href="/"', c.get(loc)[1])
        self.assertIn('class="btn wide" href="/" autofocus', c.get("/welcome?next=//evil.com/x")[1])

    def test_xss_escaped(self):
        bek = Client(USERS["member"])
        st, _, loc = bek.post("/requests/new", {"from": did("tech"), "to": did("media"), "title": "<script>alert(1)</script> xss test",
                                                "need": "<img src=x onerror=alert(1)> kerak, sababi shu", "done_when": "Ko'rinsa tayyor",
                                                "due": RQ_DUE()})
        rid = int(re.search(r"hl=(\d+)", loc).group(1))
        _, html, _ = bek.get(f"/requests?view=sent&open={rid}")
        self.assertNotIn("<script>alert(1)</script>", html)
        self.assertNotIn("<img src=x", html)
        self.assertIn("&lt;script&gt;", html)

    def test_csv_formula_injection_neutralised(self):
        from app.web import csv_response
        r = csv_response(["a"], [["=HYPERLINK(1)"], ["+1"], ["ok"]], "x.csv")
        body = r.body.decode("utf-8-sig")
        self.assertIn("'=HYPERLINK(1)", body)
        self.assertIn("'+1", body)

    def test_static_path_traversal(self):
        st, _, _ = Client().get("/static/../app/db.py")
        self.assertEqual(st, 404)
        st, _, _ = Client().get("/static/%2e%2e/run.py")
        self.assertEqual(st, 404)

    def test_admin_cannot_lock_self_out(self):
        a = Client("admin@mcompany.uz")
        me = uid("admin@mcompany.uz")
        _, html, _ = a.post(f"/users/{me}/edit", {"full_name": "Tizim Administratori", "email": "admin@mcompany.uz", "role": "member",
                                                 "is_active": "1", "lang": "uz"})
        self.assertIn("flash err", html)
        self.assertEqual(db.q1("SELECT role FROM users WHERE id=?", (me,))["role"], "admin")

    def test_cannot_open_others_notifications(self):
        n = db.ex("INSERT INTO notifications(user_id, text, link, created_at) VALUES (?,?,?,?)", (uid("jasur@mcompany.uz"), "x", "/", db.now()))
        st, _, _ = Client(USERS["member"]).get(f"/notifications/{n}")
        self.assertEqual(st, 404)

    def test_password_change_policy(self):
        c = Client("shahzod@mcompany.uz")
        _, html, _ = c.post("/me", {"current": seed.DEMO_PASSWORD, "new": "short1", "new2": "short1"})
        self.assertIn("flash err", html)
        st, _, loc = c.post("/me", {"current": seed.DEMO_PASSWORD, "new": "Yangi-Parol-2026", "new2": "Yangi-Parol-2026"})
        self.assertEqual(st, 302)
        from app.web import check_password
        self.assertTrue(check_password("Yangi-Parol-2026", db.q1("SELECT password_hash FROM users WHERE email='shahzod@mcompany.uz'")["password_hash"]))
        from app.web import hash_password
        db.ex("UPDATE users SET password_hash=? WHERE email='shahzod@mcompany.uz'", (hash_password(seed.DEMO_PASSWORD),))


class CalendarTest(unittest.TestCase):
    """Kalendar: boshliq va undan yuqorisi belgilaydi, xodim faqat ko'radi."""

    def _new(self, c, **kw):
        data = {"title": "Test belgi", "date": future(40), "kind": "important", "description": "izoh"}
        data.update(kw)
        return c.post("/calendar/new", data)

    def test_everyone_sees_calendar(self):
        for role, email in USERS.items():
            st, html, _ = Client(email).get("/calendar?m=2026-11")
            self.assertEqual(st, 200, role)
            self.assertIn("cal-grid", html, role)

    def test_member_cannot_create(self):
        c = Client(USERS["member"])
        st, _, _ = c.get("/calendar/new")
        self.assertEqual(st, 403)
        st, _, _ = self._new(c, department=did("tech"))
        self.assertEqual(st, 403)
        _, html, _ = c.get("/calendar")
        self.assertNotIn("/calendar/new", html)

    def test_head_marks_own_department_only(self):
        c = Client(USERS["head"])
        st, _, loc = self._new(c, title="Tech reliz kuni", department=did("tech"))
        self.assertEqual(st, 302)
        self.assertIn("/calendar/", loc)
        st, html, _ = self._new(c, title="Media uchun", department=did("media"))
        self.assertEqual(st, 200)
        self.assertFalse(db.q1("SELECT 1 FROM calendar_events WHERE title='Media uchun'"))
        st, html, _ = self._new(c, title="Hammaga", department="")
        self.assertFalse(db.q1("SELECT 1 FROM calendar_events WHERE title='Hammaga'"))

    def test_member_sees_own_dept_and_company_events(self):
        ex = Client(USERS["executive"])
        self._new(ex, title="Umumiy yigilish X", department="")
        self._new(ex, title="Finance yopiq belgi", department=did("finance"))
        self._new(ex, title="Media belgi X", department=did("media"))
        m = Client(USERS["member"])  # M Tech + Media
        _, html, _ = m.get("/calendar?m=" + future(40)[:7])
        self.assertIn("Umumiy yigilish X", html)
        self.assertIn("Media belgi X", html)
        self.assertNotIn("Finance yopiq belgi", html)
        fid = db.q1("SELECT id FROM calendar_events WHERE title='Finance yopiq belgi'")["id"]
        st, _, _ = m.get(f"/calendar/{fid}")
        self.assertEqual(st, 403)

    def test_member_notified(self):
        self._new(Client(USERS["head"]), title="Bildirishnoma testi", department=did("tech"))
        self.assertTrue(db.q1("SELECT 1 FROM notifications WHERE user_id=? AND text LIKE '%Bildirishnoma testi%'",
                              (uid(USERS["member"]),)))

    def test_member_cannot_edit_or_delete(self):
        self._new(Client(USERS["head"]), title="O'zgartirilmas", department=did("tech"))
        eid = db.q1("SELECT id FROM calendar_events WHERE title=?", ("O'zgartirilmas",))["id"]
        m = Client(USERS["member"])
        self.assertEqual(m.get(f"/calendar/{eid}")[0], 200)
        self.assertEqual(m.get(f"/calendar/{eid}/edit")[0], 403)
        self.assertEqual(m.post(f"/calendar/{eid}/delete", {})[0], 403)
        st, _, _ = Client(USERS["head"]).post(f"/calendar/{eid}/delete", {})
        self.assertEqual(st, 302)
        self.assertFalse(db.q1("SELECT 1 FROM calendar_events WHERE id=?", (eid,)))

    def test_bad_month_param(self):
        st, _, _ = Client(USERS["member"]).get("/calendar?m=abc'<script>")
        self.assertEqual(st, 200)


class CalendarAudienceTest(unittest.TestCase):
    """Kalendar: kim ko'radi (hammaga / tanlangan bo'lim va startaplar / faqat o'zim), takrorlanish, o'tgan kunlar, filtr."""

    def _new(self, c, **kw):
        data = {"title": "Belgi", "date": future(45), "kind": "meeting", "description": "", "audience": "chosen",
                "recurrence": "none", "link": ""}
        data.update(kw)
        return c.post("/calendar/new", data)

    def _id(self, title):
        return db.q1("SELECT id FROM calendar_events WHERE title=?", (title,))["id"]

    def test_chosen_several_departments(self):
        st, _, _ = self._new(Client(USERS["executive"]), title="Media+Finance X", dept=[did("media"), did("finance")])
        self.assertEqual(st, 302)
        eid = self._id("Media+Finance X")
        self.assertEqual(Client("madina@mcompany.uz").get(f"/calendar/{eid}")[0], 200)     # Media
        self.assertEqual(Client("shahzod@mcompany.uz").get(f"/calendar/{eid}")[0], 200)    # Finance
        self.assertEqual(Client("otabek@mcompany.uz").get(f"/calendar/{eid}")[0], 403)     # faqat M Tech
        _, html, _ = Client("otabek@mcompany.uz").get("/calendar?m=" + future(45)[:7])
        self.assertNotIn("Media+Finance X", html)

    def test_startup_audience(self):
        from app import perms
        v = db.q1("SELECT * FROM ventures ORDER BY id LIMIT 1")
        self._new(Client(USERS["executive"]), title="Startap belgisi X", ven=v["id"])
        eid = self._id("Startap belgisi X")
        for email in ("bekzod@mcompany.uz", "otabek@mcompany.uz", "madina@mcompany.uz", "nilufar@mcompany.uz",
                      "shahzod@mcompany.uz", "malika@mcompany.uz", "javohir@mcompany.uz"):
            u = db.q1("SELECT * FROM users WHERE email=?", (email,))
            expect = 200 if perms.venture_touches(v, perms.member_dept_ids(u)) else 403
            self.assertEqual(Client(email).get(f"/calendar/{eid}")[0], expect, email)

    def test_private_only_creator(self):
        self._new(Client(USERS["executive"]), title="Shaxsiy X", audience="private")
        eid = self._id("Shaxsiy X")
        self.assertEqual(Client(USERS["executive"]).get(f"/calendar/{eid}")[0], 200)
        self.assertEqual(Client(USERS["admin"]).get(f"/calendar/{eid}")[0], 403)
        self.assertEqual(Client(USERS["member"]).get(f"/calendar/{eid}")[0], 403)

    def test_head_cannot_mark_past_executive_can(self):
        h = Client(USERS["head"])
        st, html, _ = self._new(h, title="Kecha (boshliq)", date=future(-1), dept=did("tech"))
        self.assertEqual(st, 200)
        self.assertFalse(db.q1("SELECT 1 FROM calendar_events WHERE title='Kecha (boshliq)'"))
        self.assertEqual(self._new(h, title="Bugun (boshliq)", date=db.today(), dept=did("tech"))[0], 302)
        self.assertEqual(self._new(Client(USERS["executive"]), title="Kecha (rahbar)", date=future(-1), audience="company")[0], 302)
        self.assertEqual(self._new(Client(USERS["admin"]), title="Kecha (admin)", date=future(-3), audience="company")[0], 302)
        # Boshliq hammaga yoki boshqa bo'limga belgilay olmaydi
        self.assertEqual(self._new(h, title="Hammaga (boshliq)", audience="company")[0], 200)
        self.assertEqual(self._new(h, title="Mediaga (boshliq)", dept=did("media"))[0], 200)
        self.assertEqual(self._new(h, title="Hech kimga", dept="")[0], 200)

    def test_yearly_and_monthly_repeat(self):
        from app.views_calendar import occurrences
        e = {"event_date": "2026-01-31", "recurrence": "monthly"}
        self.assertEqual(occurrences(e, "2026-02-01", "2026-04-30"), ["2026-02-28", "2026-03-31", "2026-04-30"])
        self.assertEqual(occurrences({"event_date": "2024-02-29", "recurrence": "yearly"}, "2025-01-01", "2025-12-31"), ["2025-02-28"])
        self.assertEqual(occurrences({"event_date": "2026-05-10", "recurrence": "yearly"}, "2025-01-01", "2025-12-31"), [])
        self._new(Client(USERS["executive"]), title="Har yilgi X", audience="company", recurrence="yearly")
        nxt = str(int(future(45)[:4]) + 1) + future(45)[4:7]
        _, html, _ = Client(USERS["member"]).get("/calendar?m=" + nxt)
        self.assertIn("Har yilgi X", html)

    def test_filter_by_department_and_startup(self):
        ex = Client(USERS["executive"])
        self._new(ex, title="Faqat Media F", dept=did("media"))
        self._new(ex, title="Faqat Finance F", dept=did("finance"))
        m = future(45)[:7]
        _, html, _ = Client(USERS["admin"]).get(f"/calendar?m={m}&f=d:{did('media')}")
        self.assertIn("Faqat Media F", html)
        self.assertNotIn("Faqat Finance F", html)
        _, html, _ = Client(USERS["admin"]).get(f"/calendar?m={m}")
        self.assertIn("Faqat Finance F", html)
        self.assertIn('class="cal-filter"', html)
        # Xodim o'zi a'zo bo'lmagan bo'lim filtri bilan begona belgini ko'ra olmaydi
        _, html, _ = Client("otabek@mcompany.uz").get(f"/calendar?m={m}&f=d:{did('finance')}")
        self.assertNotIn("Faqat Finance F", html)

    def test_two_step_filter(self):
        ex = Client(USERS["executive"])
        v = db.q1("SELECT * FROM ventures ORDER BY id LIMIT 1")
        self._new(ex, title="Bolim F2", dept=did("media"))
        self._new(ex, title="Startap F2", ven=v["id"])
        m = future(45)[:7]
        a = Client(USERS["admin"])
        _, html, _ = a.get(f"/calendar?m={m}&f=d")
        self.assertIn("Bolim F2", html)
        self.assertNotIn("Startap F2", html)
        self.assertIn(f'value="d:{did("media")}"', html)   # 2-qadam: faqat bo'limlar ro'yxati
        self.assertNotIn(f'value="v:{v["id"]}"', html)
        _, html, _ = a.get(f"/calendar?m={m}&f=v")
        self.assertIn("Startap F2", html)
        self.assertNotIn("Bolim F2", html)
        self.assertIn(f'value="v:{v["id"]}"', html)
        self.assertNotIn(f'value="d:{did("media")}"', html)
        _, html, _ = a.get(f"/calendar?m={m}")
        self.assertIn("Bolim F2", html)
        self.assertIn("Startap F2", html)
        self.assertNotIn('class="cal-f2"', html)              # "Hammasi" - ikkinchi ro'yxat yo'q

    def test_custom_kind_typed_by_user(self):
        ex = Client(USERS["executive"])
        st, _, _ = self._new(ex, title="Tugilgan kun X", audience="company", kind_text="Tug'ilgan kun")
        self.assertEqual(st, 302)
        k = db.q1("SELECT * FROM event_kinds WHERE name=?", ("Tug'ilgan kun",))
        self.assertTrue(k)
        self.assertEqual(db.q1("SELECT kind FROM calendar_events WHERE title='Tugilgan kun X'")["kind"], f"c:{k['id']}")
        # Ikkinchi marta (boshqa registrda) yozilsa - yangi tur yaratilmaydi, standart tur nomi ham taniladi
        self._new(ex, title="Tugilgan kun Y", audience="company", kind_text="TUG'ILGAN KUN")
        self._new(ex, title="Uchrashuv Z", audience="company", kind_text="Meeting")
        self.assertEqual(db.q1("SELECT COUNT(*) n FROM event_kinds WHERE name LIKE 'tug%'")["n"], 1)
        self.assertEqual(db.q1("SELECT kind FROM calendar_events WHERE title='Uchrashuv Z'")["kind"], "meeting")
        _, html, _ = ex.get("/calendar/new")
        self.assertIn('<datalist id="kind-list">', html)
        self.assertIn("Tug&#x27;ilgan kun", html)
        _, html, _ = Client(USERS["member"]).get("/calendar?m=" + future(45)[:7])
        self.assertIn('class="cal-ev ck-custom" style="--k:', html)
        # Juda uzun tur nomi rad etiladi
        self.assertEqual(self._new(ex, title="Uzun tur", audience="company", kind_text="x" * 41)[0], 200)

    def test_calendar_search(self):
        ex = Client(USERS["executive"])
        self._new(ex, title="Qidiruv Alfa", audience="company", description="maxfiy-soz")
        self._new(ex, title="Qidiruv Beta", audience="company")
        m = future(45)[:7]
        _, html, _ = Client(USERS["member"]).get(f"/calendar?m={m}&q=maxfiy-soz")
        self.assertIn("Qidiruv Alfa", html)
        self.assertNotIn("Qidiruv Beta", html)
        self.assertIn('name="q" value="maxfiy-soz"', html)
        _, html, _ = Client(USERS["member"]).get(f"/calendar?view=year&y={m[:4]}&q=beta")
        self.assertIn("Qidiruv Beta", html)
        self.assertNotIn("Qidiruv Alfa", html)

    def test_list_switch_month_year(self):
        y, m = future(45)[:4], future(45)[:7]
        self._new(Client(USERS["executive"]), title="Royxat yil X", audience="company", date=future(45))
        _, html, _ = Client(USERS["member"]).get(f"/calendar?m={m}&list=year")
        self.assertIn("Royxat yil X", html)
        self.assertIn(f"{y}", html)
        self.assertIn("list=year", html)

    def test_year_view(self):
        self._new(Client(USERS["executive"]), title="Yil korinishi X", audience="company")
        y = future(45)[:4]
        st, html, _ = Client(USERS["member"]).get(f"/calendar?view=year&y={y}")
        self.assertEqual(st, 200)
        self.assertIn('class="ygrid"', html)
        self.assertIn("Yil korinishi X", html)
        self.assertEqual(html.count('class="ym"'), 12)

    def test_event_attendance_only_for_managers(self):
        self._new(Client(USERS["executive"]), title="Tech yig'ilish EA", dept=did("tech"), date=db.today(),
                  track_attendance="1", viewer=uid("otabek@mcompany.uz"))
        eid = self._id("Tech yig'ilish EA")
        bek = uid(USERS["member"])
        # Oddiy xodim ro'yxatni ko'rmaydi, faqat o'z holatini
        _, html, _ = Client(USERS["member"]).get(f"/calendar/{eid}")
        self.assertNotIn('name="s_', html)
        self.assertIn("badge soft", html)
        self.assertEqual(Client(USERS["member"]).post(f"/calendar/{eid}/attendance", {"occ": db.today(), f"s_{bek}": "present"})[0], 403)
        # Ruxsat berilgan xodim va bo'lim boshlig'i ko'radi
        self.assertIn('name="s_', Client("otabek@mcompany.uz").get(f"/calendar/{eid}")[1])
        h = Client(USERS["head"])
        self.assertIn('name="s_', h.get(f"/calendar/{eid}")[1])
        st, _, _ = h.post(f"/calendar/{eid}/attendance", {"occ": db.today(), f"s_{bek}": "present"})
        self.assertEqual(st, 302)
        self.assertEqual(db.q1("SELECT status FROM event_attendance WHERE event_id=? AND user_id=?", (eid, bek))["status"], "present")
        self.assertIn("ea-present", Client(USERS["member"]).get(f"/calendar/{eid}")[1])
        # Begona bo'lim boshlig'i ko'rmaydi
        self.assertEqual(Client("dilnoza@mcompany.uz").get(f"/calendar/{eid}")[0], 403)
        # Hammasi kelmadi (bulk) va kelajakdagi sana rad etiladi
        Client(USERS["executive"]).post(f"/calendar/{eid}/attendance", {"occ": db.today(), "all": "absent"})
        self.assertEqual({r["status"] for r in db.q("SELECT status FROM event_attendance WHERE event_id=?", (eid,))}, {"absent"})
        self.assertEqual(h.post(f"/calendar/{eid}/attendance", {"occ": future(5), "all": "present"})[0], 400)

    def test_day_page_shows_who_sees(self):
        self._new(Client(USERS["executive"]), title="Kun sahifasi X", dept=did("tech"), date=future(46))
        st, html, _ = Client(USERS["member"]).get("/calendar/day?date=" + future(46))
        self.assertEqual(st, 200)
        self.assertIn("Kun sahifasi X", html)
        self.assertIn("M Tech", html)
        self.assertEqual(Client(USERS["member"]).get("/calendar/day?date=bad")[0], 404)

    def test_link_must_be_http(self):
        ex = Client(USERS["executive"])
        st, _, _ = self._new(ex, title="JS havola", audience="company", link="javascript:alert(1)")
        self.assertEqual(st, 200)
        self.assertFalse(db.q1("SELECT 1 FROM calendar_events WHERE title='JS havola'"))
        self.assertEqual(self._new(ex, title="Yaxshi havola", audience="company", link="https://meet.example.com/x")[0], 302)

class BoardTest(unittest.TestCase):
    """Vazifalar: loyihalar (doskalar), ustunlar, kartalar, sudrab ko'chirish va ruxsatlar."""

    @staticmethod
    def _tech_board(name):
        st, _, loc = Client(USERS["head"]).post("/boards/new", {"goal": goal(), "name": name, "dept": did("tech"), "color": "#0061fe", "owner": str(uid(USERS["head"]))})
        assert st == 302, st
        return int(re.search(r"/boards/(\d+)", loc).group(1))

    @staticmethod
    def _col(bid, typ):
        return db.q1("SELECT id FROM board_columns WHERE board_id=? AND type=?", (bid, typ))["id"]

    def test_seed_board_visible_only_to_its_departments(self):
        from app import perms
        b = db.q1("SELECT * FROM boards WHERE name='Falco Tasks'")
        depts = perms.board_dept_ids(b)
        for email in ("bekzod@mcompany.uz", "otabek@mcompany.uz", "madina@mcompany.uz", "nilufar@mcompany.uz",
                      "shahzod@mcompany.uz", "malika@mcompany.uz", "javohir@mcompany.uz"):
            u = db.q1("SELECT * FROM users WHERE email=?", (email,))
            sees = bool(depts & perms.member_dept_ids(u))
            st, html, _ = Client(email).get(f"/boards/{b['id']}")
            self.assertEqual(st, 200 if sees else 403, email)
            _, html, _ = Client(email).get("/tasks")
            self.assertEqual("Falco Tasks" in html, sees, email)
        self.assertEqual(Client(USERS["executive"]).get(f"/boards/{b['id']}")[0], 200)

    def test_create_board_rules(self):
        bid = self._tech_board("Tech doska A")
        self.assertEqual(db.q1("SELECT COUNT(*) n FROM board_columns WHERE board_id=?", (bid,))["n"], 8)
        # Boshliq boshqa bo'lim uchun ochmaydi, xodim umuman ochmaydi
        st, _, _ = Client(USERS["head"]).post("/boards/new", {"goal": goal(), "name": "Media doska", "dept": did("media"), "owner": str(uid(USERS["head"]))})
        self.assertEqual(st, 200)
        self.assertFalse(db.q1("SELECT 1 FROM boards WHERE name='Media doska'"))
        self.assertEqual(Client(USERS["member"]).get("/boards/new")[0], 403)
        self.assertEqual(Client(USERS["member"]).post("/boards/new", {"goal": goal(), "name": "X", "dept": did("tech")})[0], 403)

    def test_add_card_move_and_status(self):
        bid = self._tech_board("Tech doska B")
        m = Client(USERS["member"])
        m.post(f"/boards/{bid}/cards", {"column": self._col(bid, "assigned"), "title": "Birinchi karta"})
        m.post(f"/boards/{bid}/cards", {"column": self._col(bid, "assigned"), "title": "Ikkinchi karta"})
        a = db.q1("SELECT * FROM tasks WHERE title='Birinchi karta'")
        b = db.q1("SELECT * FROM tasks WHERE title='Ikkinchi karta'")
        self.assertEqual((a["status"], a["assignee_id"], a["department_id"]), ("todo", uid(USERS["member"]), did("tech")))
        # Ustun ichida joy almashtirish
        m.post(f"/tasks/{b['id']}/move", {"column": self._col(bid, "assigned"), "before": a["id"]})
        order = [r["title"] for r in db.q("SELECT title FROM tasks WHERE board_id=? ORDER BY position", (bid,))]
        self.assertEqual(order, ["Ikkinchi karta", "Birinchi karta"])
        # Sudrab ko'chirish (fetch) - 204, holat ustun turiga mos
        m.extra = {"HTTP_X_REQUESTED_WITH": "fetch"}
        st, _, _ = m.post(f"/tasks/{a['id']}/move", {"column": self._col(bid, "approved")})
        self.assertEqual(st, 204)
        m.extra = {}
        self.assertEqual(db.q1("SELECT status FROM tasks WHERE id=?", (a["id"],))["status"], "done")
        st, _, _ = m.post(f"/tasks/{a['id']}/move", {"column": self._col(bid, "return_fixes")})
        self.assertEqual(db.q1("SELECT status FROM tasks WHERE id=?", (a["id"],))["status"], "done")      # sababsiz qaytarib bo'lmaydi
        st, _, _ = m.post(f"/tasks/{a['id']}/move", {"column": self._col(bid, "return_fixes"), "reason": "Rangini tuzatish kerak"})
        self.assertEqual(st, 302)
        self.assertEqual(db.q1("SELECT status FROM tasks WHERE id=?", (a["id"],))["status"], "in_progress")
        _, html, _ = m.get(f"/boards/{bid}")
        self.assertIn('draggable="true"', html)
        self.assertIn("Ikkinchi karta", html)

    def test_outsider_cannot_touch_board(self):
        bid = self._tech_board("Tech doska C")
        Client(USERS["member"]).post(f"/boards/{bid}/cards", {"column": self._col(bid, "assigned"), "title": "Yopiq karta"})
        tid = db.q1("SELECT id FROM tasks WHERE title='Yopiq karta'")["id"]
        o = Client("madina@mcompany.uz")  # faqat Media
        self.assertEqual(o.get(f"/boards/{bid}")[0], 403)
        self.assertEqual(o.post(f"/boards/{bid}/cards", {"column": self._col(bid, "assigned"), "title": "Begona"})[0], 403)
        self.assertEqual(o.post(f"/tasks/{tid}/move", {"column": self._col(bid, "approved")})[0], 403)
        self.assertEqual(o.post(f"/tasks/{tid}/delete", {})[0], 403)
        # Boshqa doskaning ustuniga ko'chirib bo'lmaydi
        other = db.q1("SELECT id FROM board_columns WHERE board_id!=? LIMIT 1", (bid,))["id"]
        self.assertEqual(Client(USERS["member"]).post(f"/tasks/{tid}/move", {"column": other})[0], 404)

    def test_columns_managed_by_head_only(self):
        bid = self._tech_board("Tech doska D")
        h, m = Client(USERS["head"]), Client(USERS["member"])
        self.assertEqual(m.post(f"/boards/{bid}/columns", {"title": "Xodim ustuni", "type": "in_review"})[0], 403)
        h.post(f"/boards/{bid}/columns", {"title": "Mijozda", "type": "in_review"})
        cid = db.q1("SELECT id FROM board_columns WHERE board_id=? AND title='Mijozda'", (bid,))["id"]
        m.post(f"/boards/{bid}/cards", {"column": cid, "title": "Mijoz kartasi"})
        self.assertEqual(db.q1("SELECT status FROM tasks WHERE title='Mijoz kartasi'")["status"], "review")
        h.post(f"/boards/columns/{cid}/edit", {"title": "Tayyor", "type": "approved"})
        self.assertEqual(db.q1("SELECT status FROM tasks WHERE title='Mijoz kartasi'")["status"], "done")
        st, _, loc = h.post(f"/boards/columns/{cid}/delete", {})
        self.assertIn("err=board.err_col_not_empty", loc)
        self.assertTrue(db.q1("SELECT 1 FROM board_columns WHERE id=?", (cid,)))

    def test_delete_card_and_board_keeps_tasks(self):
        bid = self._tech_board("Tech doska E")
        m = Client(USERS["member"])
        m.post(f"/boards/{bid}/cards", {"column": self._col(bid, "assigned"), "title": "Darhol o'chadi"})
        did_ = db.q1("SELECT id FROM tasks WHERE title=?", ("Darhol o'chadi",))["id"]
        self.assertEqual(m.post(f"/tasks/{did_}/delete", {})[0], 302)                # arxivsiz ham o'chirish mumkin
        self.assertFalse(db.q1("SELECT 1 FROM tasks WHERE id=?", (did_,)))
        m.post(f"/boards/{bid}/cards", {"column": self._col(bid, "assigned"), "title": "O'chiriladi"})
        m.post(f"/boards/{bid}/cards", {"column": self._col(bid, "assigned"), "title": "Qoladi"})
        tid = db.q1("SELECT id FROM tasks WHERE title=?", ("O'chiriladi",))["id"]
        self.assertEqual(m.post(f"/tasks/{tid}/archive", {"action": "archive"})[0], 302)
        self.assertNotIn("O'chiriladi", html.unescape(m.get(f"/boards/{bid}")[1]))   # doskada ko'rinmaydi
        arch = html.unescape(m.get("/tasks/archive")[1])
        self.assertIn("O'chiriladi", arch)                                          # arxivda bor
        self.assertIn("Tech doska E", arch)                                         # qayerdan: loyiha
        self.assertIn("Ustun: ", arch)                                              # va ustun
        self.assertIn('aria-current="page" href="/tasks/archive"', arch)            # yon menyuda Arxiv faol
        self.assertTrue(db.q1("SELECT archived_from FROM tasks WHERE id=?", (tid,))["archived_from"].startswith("Tech doska E › "))
        self.assertEqual(m.post(f"/tasks/{tid}/delete", {"back": "/tasks/archive"})[0], 302)
        self.assertFalse(db.q1("SELECT 1 FROM tasks WHERE id=?", (tid,)))
        self.assertEqual(m.post(f"/boards/{bid}/delete", {})[0], 403)
        self.assertEqual(Client(USERS["head"]).post(f"/boards/{bid}/delete", {})[0], 302)
        self.assertFalse(db.q1("SELECT 1 FROM boards WHERE id=?", (bid,)))
        r = db.q1("SELECT * FROM tasks WHERE title='Qoladi'")
        self.assertEqual((r["board_id"], r["column_id"]), (None, None))


class FilesTest(unittest.TestCase):
    """Fayllar: turi mazmunidan tekshiriladi, faqat ruxsati borlarga beriladi; eslatmalar bir marta ketadi."""

    def _task(self, c, title, files=(), **kw):
        fields = {"title": title, "description": "", "department": did("tech"), "assignee": uid(USERS["member"]),
                  "status": "todo", "priority": "normal", "due": "", "estimate": "0", "notify": "off", "goal": goal(),
                  "done_means": "Fayllar joyida va ochiladi", **kw}
        return c.post_files("/tasks/new", fields, list(files))

    def test_board_cover_image(self):
        import hashlib
        h = Client(USERS["head"])
        st, _, loc = h.post_files("/boards/new", {"goal": goal(), "name": "Oʻzbek muqova loyiha", "dept": did("tech"), "color": "#0061fe", "owner": str(uid(USERS["head"]))},
                                  [("image", "muqova.png", PNG)])
        self.assertEqual(st, 302)
        bid = int(re.search(r"/boards/(\d+)", loc).group(1))
        self.assertEqual(db.q1("SELECT name FROM boards WHERE id=?", (bid,))["name"], "Oʻzbek muqova loyiha")
        a = db.q1("SELECT * FROM attachments WHERE entity='board' AND entity_id=?", (bid,))
        self.assertEqual((a["kind"], a["mime"], a["sha256"]), ("image", "image/png", hashlib.sha256(PNG).hexdigest()))
        _, html, _ = Client(USERS["member"]).get("/tasks")
        self.assertIn(f'/files/{a["token"]}', html)
        m = Client(USERS["member"])
        st, _, _ = m.get(f'/files/{a["token"]}')
        self.assertEqual(st, 200)
        self.assertEqual(m.last_body, PNG)
        self.assertEqual(m.last_headers["Content-Type"], "image/png")
        self.assertTrue(m.last_headers["Content-Disposition"].startswith("inline"))
        self.assertEqual(Client("madina@mcompany.uz").get(f'/files/{a["token"]}')[0], 404)   # Media - begona

    def test_disguised_and_forbidden_files_rejected(self):
        b = Client(USERS["member"])
        cases = [[("image", "rasm.png", b"<svg onload=alert(1)>")], [("image", "x.svg", b"<svg/>")],
                 [("files", "sahifa.html", b"<script>alert(1)</script>")], [("files", "dastur.exe", b"MZ\x90\x00")],
                 [("files", "hujjat.pdf", b"MZ\x90\x00 not a pdf")], [("files", "matn.txt", b"\x00\x01binary")]]
        for i, fl in enumerate(cases):
            st, html, _ = self._task(b, f"Yomon fayl {i}", fl)
            self.assertEqual(st, 200, fl[0][1])
            self.assertIn("flash err", html, fl[0][1])
            self.assertFalse(db.q1("SELECT 1 FROM tasks WHERE title=?", (f"Yomon fayl {i}",)), fl[0][1])

    def test_task_files_download_and_delete(self):
        from app import files
        b = Client(USERS["member"])
        st, _, loc = self._task(b, "Fayl kartasi", [("image", "r.png", PNG), ("files", "../../etc/hisobot.pdf", PDF),
                                                    ("files", "izoh.txt", "Salom, dunyo!".encode())])
        self.assertEqual(st, 302)
        tid = db.q1("SELECT id FROM tasks WHERE title='Fayl kartasi'")["id"]
        rows = db.q("SELECT * FROM attachments WHERE entity='task' AND entity_id=? ORDER BY id", (tid,))
        self.assertEqual([r["filename"] for r in rows], ["r.png", "hisobot.pdf", "izoh.txt"])   # yo'l olib tashlandi
        pdf = rows[1]
        st, _, _ = b.get(f'/files/{pdf["token"]}')
        self.assertEqual((st, b.last_body), (200, PDF))
        self.assertTrue(b.last_headers["Content-Disposition"].startswith("attachment"))
        self.assertIn("sandbox", b.last_headers["Content-Security-Policy"])
        _, html, _ = b.get(f"/tasks/{tid}")
        self.assertIn("hisobot.pdf", html)
        self.assertEqual(Client("madina@mcompany.uz").get(f'/files/{pdf["token"]}')[0], 404)
        self.assertEqual(Client("madina@mcompany.uz").post(f'/files/{pdf["token"]}/delete', {})[0], 404)
        self.assertEqual(b.post(f'/files/{pdf["token"]}/delete', {})[0], 302)
        self.assertFalse(db.q1("SELECT 1 FROM attachments WHERE token=?", (pdf["token"],)))
        self.assertFalse(os.path.exists(files._path(pdf["token"])))
        self.assertEqual(Client().get("/files/" + "0" * 32)[0], 302)   # kirmagan - login sahifasiga

    def test_too_large_upload(self):
        from app import config
        old = config.UPLOAD_MAX_MB
        config.UPLOAD_MAX_MB = 1
        try:
            st, _, _ = self._task(Client(USERS["member"]), "Katta fayl", [("files", "katta.pdf", PDF + b"0" * (2 * 1024 * 1024))])
            self.assertEqual(st, 413)
            self.assertFalse(db.q1("SELECT 1 FROM tasks WHERE title='Katta fayl'"))
        finally:
            config.UPLOAD_MAX_MB = old

    def test_reminders_sent_once(self):
        from datetime import datetime, time as dtime, date as ddate
        from app import reminders
        b = Client(USERS["member"])
        st, _, _ = self._task(b, "Eslatmali karta", due=future(1), notify="1")
        self.assertEqual(st, 302)
        self.assertEqual(self._task(b, "Muddatsiz eslatma", notify="1")[0], 200)   # muddat kerak
        ex = Client(USERS["executive"])
        st, _, _ = ex.post("/calendar/new", {"title": "Eslatmali yig'ilish", "date": future(1), "kind": "meeting", "audience": "company",
                                             "recurrence": "none", "link": "", "notify": "1", "notify_time": "08:00"})
        self.assertEqual(st, 302)
        today = ddate.fromisoformat(db.today())

        def got(text):
            # MOS 2.0: eslatma matnida emoji yo'q - "Eslatma:" / "Vazifa muddati" bilan boshlanadi
            return db.q1("""SELECT COUNT(*) n FROM notifications WHERE user_id=? AND text LIKE ?
                            AND (text LIKE 'Eslatma:%' OR text LIKE 'Vazifa muddati%')""",
                         (uid(USERS["member"]), f"%{text}%"))["n"]
        reminders.run_due(datetime.combine(today, dtime(7, 0)))
        self.assertEqual((got("Eslatmali karta"), got("Eslatmali yig'ilish")), (0, 0))   # hali erta
        reminders.run_due(datetime.combine(today, dtime(9, 30)))
        reminders.run_due(datetime.combine(today, dtime(9, 31)))
        self.assertEqual((got("Eslatmali karta"), got("Eslatmali yig'ilish")), (1, 1))   # bir marta


class DashboardTest(unittest.TestCase):
    """Bosh sahifa: bo'limlar va tizimlari bitta blokda, soat/xarajat ko'rsatkichlari yo'q, yaqin tadbirlar bor."""

    def test_member_sees_merged_block(self):
        _, html, _ = Client(USERS["member"]).get("/")       # M Tech + Media
        self.assertIn('class="ds-grid"', html)
        self.assertEqual(html.count('<article class="ds"'), 2)
        self.assertNotIn('class="dtiles"', html)
        self.assertNotIn('<div class="apps">', html)         # alohida "Tizimlarim" bloki yo'q
        self.assertIn("/apps/", html)                         # tizimni ochish tugmasi bo'lim kartasida
        self.assertIn("Kompaniya umumiy", html)               # yaqin 7 kundagi tadbir (seed: 5 kundan keyin)

    def test_executive_sees_all_departments_no_cost(self):
        _, html, _ = Client(USERS["executive"]).get("/")
        n = db.q1("SELECT COUNT(*) n FROM departments WHERE is_active=1 AND is_hidden=0")["n"]
        self.assertEqual(html.count('<article class="ds"'), n)
        # v2: Kengash/Asoschi bosh sahifasida avval daromad; oddiy xodimda kompaniya puli ko'rinmaydi
        self.assertIn('class="ctiles home"', html)
        _, html, _ = Client(USERS["member"]).get("/")
        self.assertNotIn('class="ctiles home"', html)


class PeopleTest(unittest.TestCase):
    """Xodimlar: faqat ishchilar (CEO/admin yo'q), filtrlar, holat, faollik, yangi a'zo formasi va avatar."""

    def _member(self, a, files=(), **kw):
        fields = {"first_name": "Test", "last_name": "Xodim", "email": "testxodim@mcompany.uz", "password": STRONG_PW,
                  "password2": STRONG_PW, "role": "member", "primary": did("tech"), "profession": "QA muhandis", "level": "middle",
                  "phone": "+998 90 123 45 67", "telegram": "@test_xodim", "birth_date": "1999-05-05", "address": "Toshkent",
                  "lang": "uz", "is_active": "1", "salary_paid": "1", "monthly_salary": "0", **kw}
        return a.post_files("/users/new", fields, list(files))

    def test_monthly_salary_sets_hourly_cost(self):
        # Oylik maosh kiritiladi, soatlik narx = oylik / 176 soat; boshqa xodim ko'rmaydi
        a = Client(USERS["executive"])
        st, html, _ = self._member(a, email="oylik@mcompany.uz", monthly_salary="8800000", salary_start="1999-01-01")
        self.assertEqual(st, 200)                                    # juda eski sana - xato
        self.assertIn("flash err", html)
        self.assertEqual(self._member(a, email="oylik@mcompany.uz", monthly_salary="8800000", salary_start=db.today())[0], 302)
        r = db.q1("SELECT * FROM users WHERE email='oylik@mcompany.uz'")
        self.assertEqual(r["salary_start"], db.today())
        self.assertEqual(r["monthly_salary"], 8800000)
        self.assertEqual(r["hourly_cost"], 50000)
        _, html, _ = a.get(f"/users/{r['id']}")
        self.assertIn("8 800 000", html)
        self.assertIn("%s.%s.%s" % (db.today()[8:10], db.today()[5:7], db.today()[:4]), html)                          # admin oylikni ko'radi
        self.assertIn('name="monthly_salary"', a.get(f"/users/{r['id']}/edit")[1])
        _, html, _ = Client(USERS["member"]).get(f"/users/{r['id']}")
        self.assertNotIn("8 800 000", html)

    def test_cost_before_salary_start_is_zero(self):
        # Oylik 15-iyundan hisoblanadi: 10-iyundagi soat xarajatga qo'shilmaydi, 20-iyundagisi qo'shiladi
        x = db.ex("INSERT INTO users(full_name, email, role, hourly_cost, password_hash, created_at, salary_start) VALUES (?,?,?,?,?,?,?)",
                  ("Sana Testov", "sanatest@mcompany.uz", "member", 1000, "x", db.now(), "2025-06-15"))
        d = did("tech")
        for day, cost in (("2025-06-10", 5000), ("2025-06-20", 7000)):
            db.ex("INSERT INTO timelogs(user_id, department_id, work_date, hours, cost, created_at) VALUES (?,?,?,?,?,?)",
                  (x, d, day, 5 if cost == 5000 else 7, cost, db.now()))
        _, html, _ = Client(USERS["executive"]).get("/reports?month=2025-06")
        row = re.search(r"Sana Testov.*?</tr>", html, re.S).group(0)
        self.assertIn("7 000", row)
        self.assertNotIn("12 000", row)

    def test_salary_is_optional(self):
        # Ikkinchi (shaxsiy) akkaunt: "Oylik to'lanadi" belgisi yo'q - maosh 0, xarajat hisoblanmaydi
        a = Client(USERS["executive"])
        fields = {"monthly_salary": "5000000", "salary_start": "2025-01-01"}
        self.assertEqual(self._member(a, email="ikkinchi@mcompany.uz", salary_paid="", **fields)[0], 302)
        r = db.q1("SELECT * FROM users WHERE email='ikkinchi@mcompany.uz'")
        self.assertEqual((r["salary_paid"], r["monthly_salary"], r["hourly_cost"], r["salary_start"]), (0, 0, 0, None))
        db.ex("INSERT INTO timelogs(user_id, department_id, work_date, hours, cost, created_at) VALUES (?,?,?,?,?,?)",
              (r["id"], did("tech"), "2025-07-10", 3, 9000, db.now()))
        _, html, _ = a.get("/reports?month=2025-07")
        row = re.search(r"Test Xodim.*?</tr>", html, re.S).group(0)
        self.assertNotIn("9 000", row)
        _, html, _ = a.get(f"/users/{r['id']}")
        self.assertIn("Oylik to&#x27;lanmaydi", html)
        self.assertIn('data-showif="salary_paid=1"', a.get(f"/users/{r['id']}/edit")[1])

    def test_only_workers_listed(self):
        _, html, _ = Client(USERS["executive"]).get("/users")
        body = re.sub(r"<aside.*?</aside>|<details class=\"kmenu umenu\">.*?</details>", "", html, flags=re.S)
        self.assertNotIn("Aziz Karimov", body)            # Asoschi Inner Circle ro'yxatida ko'rinmaydi (hech kimga)
        self.assertNotIn("Tizim Administratori", body)     # texnik admin - yo'q
        self.assertIn("Jasur Tursunov", body)
        self.assertIn("Bekzod Yusupov", body)

    def test_add_member_with_profile_and_avatar(self):
        a = Client(USERS["executive"])
        st, _, loc = self._member(a, [("avatar", "yuz.png", PNG)])
        self.assertEqual(st, 302)
        x = db.q1("SELECT * FROM users WHERE email='testxodim@mcompany.uz'")
        self.assertEqual((x["full_name"], x["phone"], x["telegram"], x["level"], x["profession"], x["birth_date"]),
                         ("Test Xodim", "+998901234567", "test_xodim", "middle", "QA muhandis", "1999-05-05"))
        self.assertTrue(x["avatar"])
        b = Client(USERS["member"])                         # M Tech hamkasbi
        st, _, _ = b.get(f"/users/{x['id']}/avatar")
        self.assertEqual((st, b.last_body), (200, PNG))
        self.assertEqual(Client("madina@mcompany.uz").get(f"/users/{x['id']}/avatar")[0], 200)   # rasm - hammaga
        _, html, _ = b.get("/users")
        self.assertIn(f"/users/{x['id']}/avatar", html)
        # Tug'ilgan sana va manzil hamkasbga ko'rinmaydi, admin ko'radi
        self.assertNotIn("05.05.1999", b.get(f"/users/{x['id']}")[1])        # to'liq sana - maxfiy
        self.assertIn("5-may", html_mod.unescape(b.get(f"/users/{x['id']}")[1]))   # tug'ilgan kun (kun+oy) - hammaga
        self.assertIn("05.05.1999", a.get(f"/users/{x['id']}")[1])

    def test_member_form_validation(self):
        a = Client(USERS["executive"])
        for kw in ({"email": "v1@mcompany.uz", "phone": "12345"}, {"email": "v2@mcompany.uz", "telegram": "@a"},
                   {"email": "v3@mcompany.uz", "password2": "Boshqa-Parol-2026"}, {"email": "v4@mcompany.uz", "birth_date": "2999-01-01"},
                   {"email": "v5@mcompany.uz", "first_name": ""}):
            st, html, _ = self._member(a, **kw)
            self.assertEqual(st, 200, kw)
            self.assertIn("flash err", html, kw)
            self.assertFalse(db.q1("SELECT 1 FROM users WHERE email=?", (kw["email"],)), kw)
        st, html, _ = self._member(a, [("avatar", "x.png", b"<svg/>")], email="v6@mcompany.uz")
        self.assertIn("flash err", html)

    def test_filters_and_search(self):
        a = Client(USERS["executive"])
        _, html, _ = a.get("/users?q=texnik")
        self.assertIn("Jasur Tursunov", html)
        self.assertNotIn("Bekzod Yusupov", html)
        _, html, _ = a.get("/users?q=videograf")
        self.assertIn("Madina Qodirova", html)
        self.assertNotIn("Bekzod Yusupov", html)
        _, html, _ = a.get("/users?status=busy")
        self.assertNotIn("pstate free", html)

    def test_activity_only_for_managers(self):
        # Work: hissa (tasdiqlangan vazifalar), kirish/AppOpen loglari emas. Hamma ko'radi, sarlavha - faqat ruxsati borga.
        st, html, _ = Client(USERS["member"]).get("/users?tab=work")
        self.assertEqual(st, 200)
        self.assertNotIn("AppOpen", html)
        self.assertNotIn("Onboarding", html)
        self.assertIn('href="/users?tab=work"', Client(USERS["member"]).get("/users")[1])

    def test_toggle_active(self):
        a = Client(USERS["executive"])
        self._member(a, email="toggle@mcompany.uz", first_name="Toggle")
        x = uid("toggle@mcompany.uz")
        self.assertEqual(Client(USERS["member"]).post(f"/users/{x}/toggle", {})[0], 403)
        self.assertEqual(a.post(f"/users/{x}/toggle", {})[0], 302)
        self.assertEqual(db.q1("SELECT is_active FROM users WHERE id=?", (x,))["is_active"], 0)
        self.assertEqual(Client(USERS["admin"]).post(f"/users/{uid(USERS['admin'])}/toggle", {})[0], 302)   # o'zini o'chira olmaydi
        self.assertEqual(db.q1("SELECT is_active FROM users WHERE email=?", (USERS["admin"],))["is_active"], 1)


class MessengerTest(unittest.TestCase):
    """Messenger: xodim haqidagi fikr faqat o'sha bo'lim boshlig'iga (va rahbariyatga) boradi."""

    def _fb(self, c, dept, about, body, sentiment="negative", anon=False):
        data = {"about": about, "sentiment": sentiment, "body": body}
        if anon:
            data["anon"] = "1"
        return c.post(f"/messenger/dept/{did(dept)}", data)

    def _id(self, body):
        return db.q1("SELECT id FROM feedback WHERE body=?", (body,))["id"]

    def test_everyone_opens_messenger(self):
        for role, email in USERS.items():
            st, html, _ = Client(email).get("/messenger")
            self.assertEqual(st, 200, role)
            self.assertIn("mgrid", html, role)

    def test_feedback_goes_to_head_not_employee(self):
        body = "Madina haqida test fikr 1"
        st, _, _ = self._fb(Client(USERS["member"]), "media", uid("madina@mcompany.uz"), body)
        self.assertEqual(st, 302)
        fid = self._id(body)
        self.assertEqual(Client("dilnoza@mcompany.uz").get(f"/messenger/{fid}")[0], 200)   # Media boshlig'i
        self.assertEqual(Client(USERS["executive"]).get(f"/messenger/{fid}")[0], 200)
        self.assertEqual(Client("madina@mcompany.uz").get(f"/messenger/{fid}")[0], 403)    # o'zi ko'rmaydi
        self.assertEqual(Client(USERS["head"]).get(f"/messenger/{fid}")[0], 403)           # boshqa bo'lim boshlig'i
        self.assertTrue(db.q1("SELECT 1 FROM notifications WHERE user_id=? AND link=?", (uid("dilnoza@mcompany.uz"), f"/messenger/{fid}")))
        self.assertFalse(db.q1("SELECT 1 FROM notifications WHERE user_id=? AND link=?", (uid("madina@mcompany.uz"), f"/messenger/{fid}")))

    def test_anonymous_removed(self):
        # Anonim yuborish olib tashlangan: "anon=1" yuborilsa ham muallif saqlanadi
        body = "Anonim test fikri 2"
        self._fb(Client(USERS["member"]), "media", uid("madina@mcompany.uz"), body, "positive", anon=True)
        r = db.q1("SELECT * FROM feedback WHERE body=?", (body,))
        self.assertEqual(r["author_id"], uid(USERS["member"]))
        self.assertEqual(r["is_anonymous"], 0)
        self.assertNotIn('name="anon"', Client(USERS["member"]).get(f"/messenger/dept/{did('media')}")[1])
        self.assertNotIn('name="anon"', Client(USERS["member"]).get(f"/messenger/to/{uid('madina@mcompany.uz')}")[1])

    def test_cannot_rate_non_member_or_self(self):
        c = Client(USERS["member"])
        st, _, _ = self._fb(c, "media", uid("otabek@mcompany.uz"), "Otabek Media'da emas")
        self.assertEqual(st, 200)
        st, _, _ = self._fb(c, "tech", uid(USERS["member"]), "O'zim haqimda")
        self.assertEqual(st, 200)
        self.assertFalse(db.q1("SELECT 1 FROM feedback WHERE body IN ('Otabek Media''da emas', 'O''zim haqimda')"))

    def test_member_has_no_inbox(self):
        self.assertEqual(Client(USERS["member"]).get("/messenger/inbox")[0], 403)
        self.assertEqual(Client(USERS["head"]).get("/messenger/inbox")[0], 200)

    def test_sos_only_founder_reads(self):
        ceo = uid(USERS["executive"])
        db.ex("DELETE FROM feedback WHERE author_id=?", (uid(USERS["member"]),))
        body = "SOS test xabari uchinchi marta"
        st, _, _ = Client(USERS["member"]).post(f"/messenger/to/{ceo}?sos=1", {"body": body})
        self.assertEqual(st, 302)
        r = db.q1("SELECT * FROM feedback WHERE body LIKE ?", ("%" + body,))
        self.assertEqual(r["kind"], "sos")
        # oddiy "Asoschiga yozish" - SOS emas
        Client(USERS["member"]).post(f"/messenger/to/{ceo}", {"body": "Oddiy xabar asoschiga 3 marta"})
        self.assertEqual(db.q1("SELECT kind FROM feedback WHERE body LIKE '%Oddiy xabar asoschiga 3 marta'")["kind"], "message")
        # yangi varaq: SOS tugmasi + mavzu, xabar boshida mavzu yoziladi
        db.ex("UPDATE feedback SET created_at='2020-01-01 00:00:00' WHERE author_id=?", (uid(USERS["member"]),))   # kunlik chegara
        Client(USERS["member"]).post(f"/messenger/to/{ceo}", {"body": "Varaqdan SOS uchinchi marta", "sos": "1", "topic": "1", "raised": "2"})
        x = db.q1("SELECT * FROM feedback WHERE body LIKE '%Varaqdan SOS uchinchi marta'")
        self.assertEqual(x["kind"], "sos")
        self.assertIn("Huquqiy tahdid", x["body"])
        self.assertEqual(Client(USERS["executive"]).get(f"/messenger/{r['id']}")[0], 200)
        self.assertEqual(Client(USERS["admin"]).get(f"/messenger/{r['id']}")[0], 403)
        self.assertEqual(Client(USERS["head"]).get(f"/messenger/{r['id']}")[0], 403)

    def test_no_sentiment_anymore(self):
        body = "Sentimentsiz fikr 4"
        st, _, _ = self._fb(Client(USERS["member"]), "media", uid("madina@mcompany.uz"), body, sentiment="")
        self.assertEqual(st, 302)
        self.assertIsNone(db.q1("SELECT sentiment FROM feedback WHERE body=?", (body,))["sentiment"])
        _, html, _ = Client("dilnoza@mcompany.uz").get("/messenger/inbox")
        self.assertNotIn("?s=positive", html)
        self.assertNotIn('name="sentiment"', Client(USERS["member"]).get(f"/messenger/dept/{did('media')}")[1])

    def test_department_channels(self):
        a = Client(USERS["admin"])
        d = db.q1("SELECT * FROM departments WHERE code='media'")
        form = {"name": d["name"], "code": d["code"], "subdomain": d["subdomain"], "color": d["color"], "logo": d["logo"],
                "description": d["description"], "is_active": "1"}
        st, html, _ = a.post(f"/departments/{d['id']}/edit", {**form, "channel_url": "javascript:alert(1)"})
        self.assertEqual(st, 200)
        self.assertIn("flash err", html)
        st, _, _ = a.post(f"/departments/{d['id']}/edit", {**form, "channel_url": "https://t.me/+mediaTest"})
        self.assertEqual(st, 302)
        _, html, _ = Client(USERS["member"]).get("/messenger")
        self.assertIn('href="https://t.me/+mediaTest"', html)
        self.assertIn('rel="noopener noreferrer"', html)
        self.assertIn('class="chero"', html)
        self.assertIn(f"/messenger/dept/{did('media')}", html)   # bo'lim sahifasi: odamlar va kanal
        _, html, _ = Client(USERS["member"]).get(f"/messenger/dept/{did('media')}")
        self.assertIn("Madina Qodirova", html)
        self.assertIn(f"/messenger/to/{uid('madina@mcompany.uz')}", html)
        self.assertIn('href="https://t.me/+mediaTest"', html)
        _, html, _ = Client(USERS["member"]).get("/messenger?tab=officers")
        self.assertIn("/messenger/to/", html)

    def test_requests_live_inside_messenger(self):
        c = Client(USERS["member"])
        _, html, _ = c.get("/")
        nav = re.search(r'<nav.*?</nav>', html, re.S).group(0)
        self.assertNotIn('href="/requests"', nav)                 # alohida menyu bandi yo'q
        self.assertIn('href="/messenger"', nav)
        _, html, _ = c.get("/messenger")
        self.assertIn('href="/requests"', html)                    # Messenger tabi
        self.assertIn(f'/requests/new?to={did("media")}', html)    # bo'lim kartasida "Ariza yuborish"
        self.assertNotIn('class="founder"', html)                  # Bo'limlar tabida asoschi emas, M Company
        self.assertIn('class="chero"', html)
        _, html, _ = c.get("/requests")
        self.assertIn('href="/messenger/sent"', html)                # Messenger tablari arizalar sahifasida ham
        self.assertIn('aria-current="page" href="/messenger"', html)

    def test_hero_on_top_three_tabs_channel_first(self):
        _, html, _ = Client(USERS["member"]).get("/messenger")
        self.assertLess(html.index('class="chero"'), html.index('class="seg mseg"'))   # kompaniya tepada, tablar pastda
        seg = re.search(r'<div class="seg mseg">.*?</div>', html, re.S).group(0)
        self.assertEqual(seg.count("<a "), 2)                      # Bo'limlar | Chief/Menejerlar
        self.assertIn("?tab=officers", seg)
        self.assertIn(">Leaders<", seg)                         # Chief yo'q - o'rniga menejerlar
        card = re.search(r'<div class="ccard-acts">.*?</div>', html, re.S).group(0)
        self.assertNotIn("/requests/new", card.split("</a>")[0].split("</span>")[0])    # avval kanal, keyin ariza

    def test_officers_tab_ceo_managers_tab_expand(self):
        # Chief Officer (rank III) yo'q bo'lsa - "Menejerlar" tabida bo'lim menejerlari (rank IV) chiqadi
        _, html, _ = Client(USERS["member"]).get("/messenger?tab=officers")
        self.assertIn('class="fcard"', html)              # asoschi - tablardan yuqorida
        self.assertNotIn('class="ocard"', html)
        self.assertIn('class="ccard pcard"', html)                 # bo'lim kartasi uslubida, rasm dumaloq
        panel = html.split('data-tab="officers"')[-1]
        self.assertIn(">Leaders<", html)
        self.assertIn("Otabek Ergashev", panel)                    # rank IV menejer shu yerda
        self.assertNotIn("Jasur Tursunov", panel)                  # rank II Kengash - bu tabda emas
        # Chief Officer (rank III) paydo bo'lsa - tab nomi "Leaders", chieflar chiqadi
        _orig = db.q1("SELECT rank FROM users WHERE email='jasur@mcompany.uz'")["rank"]
        db.ex("UPDATE users SET rank=3 WHERE email='jasur@mcompany.uz'")
        try:
            _, html, _ = Client(USERS["member"]).get("/messenger?tab=officers")
            self.assertIn(">Leaders<", html)
            panel = html.split('data-tab="officers"')[-1]
            self.assertIn("Jasur Tursunov", panel)
            self.assertLess(html.index('class="fcard"'), html.index("Jasur Tursunov"))
            self.assertIn("M Tech", re.search(r"Jasur Tursunov.*?</article>", html, re.S).group(0))
        finally:
            db.ex("UPDATE users SET rank=? WHERE email='jasur@mcompany.uz'", (_orig,))

    def test_message_to_any_colleague_only_recipient_reads(self):
        c = Client(USERS["head"])
        self.assertEqual(c.get(f"/messenger/to/{uid('madina@mcompany.uz')}")[0], 200)
        self.assertEqual(c.get(f"/messenger/to/{uid(USERS['head'])}")[0], 404)        # o'ziga emas
        body = "Madinaga shaxsiy xabar 5"
        self.assertEqual(c.post(f"/messenger/to/{uid('madina@mcompany.uz')}", {"body": body})[0], 302)
        fid = self._id(body)
        self.assertEqual(Client("madina@mcompany.uz").get(f"/messenger/{fid}")[0], 200)
        self.assertEqual(Client("dilnoza@mcompany.uz").get(f"/messenger/{fid}")[0], 403)   # boshlig'i ham o'qimaydi
        self.assertEqual(Client(USERS["admin"]).get(f"/messenger/{fid}")[0], 403)


class TranslationSyncTest(unittest.TestCase):
    """Kodda o'zgargan standart matnlar bazaga yetib boradi; admin tahrirlagani esa saqlanadi."""

    def test_defaults_update_custom_kept(self):
        from app import i18n
        db.ex("UPDATE translations SET uz='eski matn', is_custom=0 WHERE key='fb.about_us'")
        db.ex("UPDATE translations SET uz='admin matni', is_custom=1 WHERE key='fb.tab.managers'")
        i18n.sync_defaults()
        self.assertEqual(db.q1("SELECT uz FROM translations WHERE key='fb.about_us'")["uz"], "Biz haqimizda")
        self.assertEqual(db.q1("SELECT uz FROM translations WHERE key='fb.tab.managers'")["uz"], "admin matni")
        db.ex("UPDATE translations SET is_custom=0 WHERE key='fb.tab.managers'")
        i18n.sync_defaults()
        self.assertEqual(db.q1("SELECT uz FROM translations WHERE key='fb.tab.managers'")["uz"], "Menejerlar")


class AdminOnlyTest(unittest.TestCase):
    def test_admin_pages(self):
        for role, email in USERS.items():
            c = Client(email)
            for p in ("/admin/audit", "/admin/translations", "/admin/settings", "/admin/apps"):
                st, _, _ = c.get(p)
                self.assertEqual(st, 200 if role == "admin" else 403, f"{role} {p}")


STRONG_PW = "Kuchli-Parol-2026"


def _signup(ip, **over):
    """Ro'yxatdan o'tish formasini to'ldirib yuboradi (forma 10 soniya oldin ochilgandek)."""
    from app import security
    c = Client()
    c.ip = ip
    c.get("/register")
    data = {"csrf": c.cookies.get("mos_pre", ""), "stamp": security.sign(int(time.time()) - 10),
            "full_name": "Aziza Karimova", "email": f"aziza.{ip.replace('.', '')}@mcompany.uz", "phone": "+998 90 111 22 33",
            "department": did("media"), "password": STRONG_PW, "password2": STRONG_PW, "consent": "1", "ip_consent": "1"}
    data.update(over)
    return c, c.post("/register", data, csrf=False)


class NoPublicFaceTest(unittest.TestCase):
    """MOS 2.0: ro'yxatdan o'tish, parolni tiklash va ochiq yuz yo'q."""

    def test_no_signup_no_reset(self):
        for p in ("/register", "/register/done", "/reset", "/reset/verify", "/login/2fa"):
            self.assertEqual(Client().get(p)[0], 404, p)
        _, html, _ = Client().get("/login")
        for bad in ('href="/register"', 'href="/reset"', "Prototype", "Parolni unutdingizmi"):
            self.assertNotIn(bad, html)
        self.assertIn("Kirish faqat M Company xodimlari uchun", html)

    def test_nothing_indexable(self):
        st, body, _ = Client().get("/robots.txt")
        self.assertEqual(body, "User-agent: *\nDisallow: /\n")
        c = Client()
        c.get("/login")
        self.assertEqual(c.last_headers.get("X-Robots-Tag"), "noindex, nofollow")


class AuditFixesTest(unittest.TestCase):
    """To'liq tekshiruvda topilgan kamchiliklar: huquq orttirish, yo'naltirish, parol taxmini, sozlamalar, rollar jadvali."""

    @classmethod
    def setUpClass(cls):
        from app.web import hash_password
        if not db.q1("SELECT 1 FROM users WHERE email='hrsecret@mcompany.uz'"):
            x = db.ex("INSERT INTO users(full_name, email, role, hourly_cost, password_hash, created_at) VALUES (?,?,?,?,?,?)",
                      ("HR Maxfiy", "hrsecret@mcompany.uz", "member", 0, hash_password(seed.DEMO_PASSWORD), db.now()))
            db.ex("INSERT INTO memberships(user_id, department_id, is_primary, is_head) VALUES (?,?,1,0)", (x, did("hr")))

    def test_cannot_gain_venture_access_by_linking(self):
        from app import perms
        v = db.q1("SELECT * FROM ventures ORDER BY id LIMIT 1")
        u = db.q1("SELECT * FROM users WHERE email='hrsecret@mcompany.uz'")
        self.assertFalse(perms.can_view_venture(u, v))
        c = Client("hrsecret@mcompany.uz")
        st, html, _ = c.post("/requests/new", {"from": did("hr"), "to": did("tech"), "title": "Maxfiy loyiha ariza",
                                               "venture": v["id"], "priority": "normal"})
        self.assertEqual(st, 200)
        self.assertFalse(db.q1("SELECT 1 FROM requests WHERE title='Maxfiy loyiha ariza'"))
        st, html, _ = c.post("/tasks/new", {"goal": goal(), "title": "Maxfiy loyiha vazifa", "department": did("hr"), "venture": v["id"],
                                            "assignee": u["id"], "status": "todo", "priority": "normal"})
        self.assertEqual(st, 200)
        self.assertFalse(db.q1("SELECT 1 FROM tasks WHERE title='Maxfiy loyiha vazifa'"))
        self.assertFalse(perms.can_view_venture(u, v))
        self.assertEqual(c.get(f"/ventures/{v['id']}")[0], 403)
        # Mavjud bo'lmagan loyiha ham 500 emas, rad etiladi
        st, _, _ = Client(USERS["admin"]).post("/tasks/new", {"goal": goal(), "title": "Yo'q loyiha", "department": did("tech"), "venture": 99999,
                                                              "status": "todo", "priority": "normal"})
        self.assertEqual(st, 200)

    def test_no_backslash_open_redirect(self):
        m = Client(USERS["member"])
        n = db.ex("INSERT INTO notifications(user_id, text, link, created_at) VALUES (?,?,?,?)",
                  (uid(USERS["member"]), "x", "/\\evil.example", db.now()))
        self.assertEqual(m.get(f"/notifications/{n}")[2], "/")
        self.assertEqual(m.post("/lang", {"lang": "uz", "next": "/\\evil.example"})[2], "/")

    def test_password_change_guess_limited(self):
        c = Client("malika@mcompany.uz")
        try:
            for _ in range(5):
                c.post("/me", {"current": "notmypassword", "new": STRONG_PW, "new2": STRONG_PW})
            _, html, _ = c.post("/me", {"current": seed.DEMO_PASSWORD, "new": STRONG_PW, "new2": STRONG_PW})
            self.assertIn("flash err", html)                 # to'g'ri parol ham 15 daqiqa qabul qilinmaydi
            from app.web import check_password
            self.assertTrue(check_password(seed.DEMO_PASSWORD, db.q1("SELECT password_hash FROM users WHERE email='malika@mcompany.uz'")["password_hash"]))
        finally:
            from app.web import hash_password
            db.ex("DELETE FROM login_attempts WHERE key LIKE 'pwchange:%'")
            db.ex("UPDATE users SET password_hash=? WHERE email='malika@mcompany.uz'", (hash_password(seed.DEMO_PASSWORD),))

    def test_logout_other_devices(self):
        a, b = Client("nilufar@mcompany.uz"), Client("nilufar@mcompany.uz")
        self.assertIn('value="logout_others"', a.get("/me")[1])
        self.assertEqual(a.post("/me", {"action": "logout_others"})[0], 302)
        self.assertEqual(b.get("/")[0], 302)               # ikkinchi qurilma chiqarildi
        self.assertEqual(a.get("/")[0], 200)               # joriysi qoldi

    def test_role_change_ends_sessions(self):
        c = Client("javohir@mcompany.uz")
        x = db.q1("SELECT * FROM users WHERE email='javohir@mcompany.uz'")
        ms = db.q("SELECT * FROM memberships WHERE user_id=? ORDER BY is_primary DESC", (x["id"],))
        form = {"first_name": "Javohir", "last_name": "Rasulov", "email": x["email"], "role": "head", "lang": "uz", "is_active": "1",
                "primary": ms[0]["department_id"], "secondary": ms[1]["department_id"] if len(ms) > 1 else "", "salary_paid": "1", "monthly_salary": str(85000 * 176)}
        a = Client(USERS["admin"])
        try:
            self.assertEqual(a.post(f"/users/{x['id']}/edit", form)[0], 302)
            self.assertEqual(c.get("/")[0], 302)           # rol o'zgardi - qayta kirish kerak
        finally:
            a.post(f"/users/{x['id']}/edit", {**form, "role": "member"})

    def test_settings_values_validated(self):
        a = Client(USERS["admin"])
        st, _, loc = a.post("/admin/settings", {"s_cookie_domain": ".evil; Path=/", "s_session_hours": "9999"})
        self.assertIn("err=settings.err_value", loc)
        self.assertEqual(db.setting("cookie_domain"), "")
        self.assertEqual(db.setting("session_hours"), "12")
        st, _, loc = a.post("/admin/settings", {"new_key": "Bad Key!", "new_value": "x"})
        self.assertIn("err=", loc)
        self.assertFalse(db.q1("SELECT 1 FROM settings WHERE key='Bad Key!'"))

    def test_file_has_single_strict_csp(self):
        c = Client(USERS["head"])
        st, _, loc = c.post_files("/boards/new", {"goal": goal(), "name": "CSP doska", "dept": did("tech"), "owner": str(uid(USERS["head"]))}, [("image", "c.png", PNG)])
        tok = db.q1("SELECT token FROM attachments WHERE entity='board' ORDER BY id DESC LIMIT 1")["token"]
        c.get(f"/files/{tok}")
        self.assertIn("sandbox", c.last_headers["Content-Security-Policy"])

    def test_permissions_page_lists_new_modules(self):
        _, html, _ = Client(USERS["member"]).get("/permissions")
        from app.i18n import t
        for key in ("ea.title", "ppl.tab_activity", "nav.signups", "board.tab_boards"):
            self.assertIn(t("uz", key).replace("'", "&#x27;"), html, key)


class LatestFixesTest(unittest.TestCase):
    """CEO vazifa beradi, tur rangi, fayl tahrirlash."""

    def test_ceo_gives_tasks_and_cards(self):
        ceo = Client(USERS["executive"])
        self.assertEqual(ceo.get("/tasks/new")[0], 200)
        st, _, loc = ceo.post("/tasks/new", {"goal": goal(), "title": "CEO topshirig'i", "department": did("tech"), "assignee": uid(USERS["member"]),
                                             "status": "todo", "priority": "high"})
        self.assertEqual(st, 200)                            # boshqa odamga: muddat va "bajarildi degani" majburiy
        st, _, loc = ceo.post("/tasks/new", {"goal": goal(), "title": "CEO topshirig'i", "department": did("tech"), "assignee": uid(USERS["member"]),
                                             "status": "todo", "priority": "high", "due": future(3), "done_means": "Hisobot yuborilgan"})
        self.assertEqual(st, 302)
        x = db.q1("SELECT * FROM tasks WHERE title=?", ("CEO topshirig'i",))
        self.assertEqual((x["assignee_id"], x["creator_id"]), (uid(USERS["member"]), uid(USERS["executive"])))
        b = db.q1("SELECT * FROM boards ORDER BY id LIMIT 1")
        col = db.q1("SELECT id FROM board_columns WHERE board_id=? ORDER BY position LIMIT 1", (b["id"],))["id"]
        self.assertEqual(ceo.post(f"/boards/{b['id']}/cards", {"column": col, "title": "CEO kartasi"})[0], 302)
        self.assertIsNone(db.q1("SELECT assignee_id FROM tasks WHERE title='CEO kartasi'")["assignee_id"])   # o'ziga emas
        _, html, _ = ceo.get("/tasks/all?given=1")
        self.assertIn("CEO topshirig", html)
        self.assertNotIn('name="mine"', html)               # CEO ga vazifa berilmaydi: "faqat meniki" yo'q
        _, html, _ = ceo.get("/")
        self.assertIn("CEO topshirig", html)                # bosh sahifada "Men bergan vazifalar"
        # Oddiy xodim boshqa bo'limda vazifa ocholmaydi
        self.assertEqual(Client(USERS["member"]).post("/tasks/new", {"goal": goal(), "title": "Begona", "department": did("finance"),
                                                                     "status": "todo", "priority": "normal"})[0], 200)

    def test_custom_kind_color(self):
        ex = Client(USERS["executive"])
        base = {"date": future(50), "audience": "company", "recurrence": "none", "link": "", "description": ""}
        ex.post("/calendar/new", {**base, "title": "Rangli tur 1", "kind_text": "Asosiy tadbir", "kind_color": "#123abc"})
        k = db.q1("SELECT * FROM event_kinds WHERE name='Asosiy tadbir'")
        self.assertEqual(k["color"], "#123abc")
        ex.post("/calendar/new", {**base, "title": "Rangli tur 2", "kind_text": "asosiy tadbir", "kind_color": "#00ff00"})
        self.assertEqual(db.q1("SELECT color FROM event_kinds WHERE id=?", (k["id"],))["color"], "#00ff00")
        ex.post("/calendar/new", {**base, "title": "Rangli tur 3", "kind_text": "Boshqa tur", "kind_color": "red;x"})
        self.assertRegex(db.q1("SELECT color FROM event_kinds WHERE name='Boshqa tur'")["color"], r"^#[0-9a-f]{6}$")

    def test_edit_file_rename_and_replace(self):
        b = Client(USERS["member"])
        st, _, loc = b.post_files("/tasks/new", {"goal": goal(), "title": "Tahrir fayl", "department": did("tech"), "assignee": uid(USERS["member"]),
                                                  "status": "todo", "priority": "normal"}, [("files", "eski.pdf", PDF)])
        a = db.q1("SELECT * FROM attachments WHERE filename='eski.pdf' ORDER BY id DESC LIMIT 1")
        self.assertEqual(b.post_files(f"/files/{a['token']}/edit", {"name": "yangi nom"}, [])[0], 302)
        self.assertEqual(db.q1("SELECT filename FROM attachments WHERE id=?", (a["id"],))["filename"], "yangi nom.pdf")
        pdf2 = PDF + b"% ikkinchi versiya\n"
        b.post_files(f"/files/{a['token']}/edit", {"name": ""}, [("file", "v2.pdf", pdf2)])
        r = db.q1("SELECT * FROM attachments WHERE id=?", (a["id"],))
        self.assertNotEqual(r["token"], a["token"])
        b.get(f"/files/{r['token']}")
        self.assertEqual(b.last_body, pdf2)
        # Noto'g'ri tur bilan almashtirib bo'lmaydi, begona tahrir qilolmaydi
        b.post_files(f"/files/{r['token']}/edit", {}, [("file", "x.pdf", b"MZ\x90\x00")])
        self.assertEqual(db.q1("SELECT token FROM attachments WHERE id=?", (a["id"],))["token"], r["token"])
        self.assertEqual(Client("madina@mcompany.uz").post_files(f"/files/{r['token']}/edit", {"name": "hack"}, [])[0], 404)


class DbLockTest(unittest.TestCase):
    """Takroriy eslatma yoki xato yozuv bazani boshqa oqimlar uchun qulflab qo'ymasligi ("database is locked")."""

    def _write_from_other_thread(self, key):
        import threading
        res = {}

        def other():
            try:
                db.ex("INSERT INTO reminders_sent(key, created_at) VALUES (?, ?)", (key, db.now()))
                res["ok"] = True
            except Exception as e:  # noqa: BLE001
                res["err"] = repr(e)
        th = threading.Thread(target=other)
        th.start()
        th.join(30)
        return res

    def test_duplicate_reminder_keeps_db_writable(self):
        from app import reminders
        self.assertTrue(reminders._claim("lock-test-1"))
        self.assertFalse(reminders._claim("lock-test-1"))          # takroriy - xatosiz False
        self.assertFalse(db.get().in_transaction)
        self.assertTrue(self._write_from_other_thread("lock-test-other-1").get("ok"))

    def test_failed_write_is_rolled_back(self):
        import sqlite3
        db.ex("INSERT INTO reminders_sent(key, created_at) VALUES ('lock-test-2', 'x')")
        with self.assertRaises(sqlite3.IntegrityError):
            db.ex("INSERT INTO reminders_sent(key, created_at) VALUES ('lock-test-2', 'x')")
        self.assertFalse(db.get().in_transaction)
        self.assertTrue(self._write_from_other_thread("lock-test-other-2").get("ok"))

    def test_viewers_are_clickable_chips(self):
        _, html, _ = Client(USERS["executive"]).get("/calendar/new")
        self.assertIn('class="vpick"', html)
        self.assertIn('type="checkbox" name="viewer"', html)
        self.assertNotIn('name="viewer" multiple', html)



class V2RevenueTest(unittest.TestCase):
    """v2: ranklar, savdo, tasdiq yo'naltirish, pul, Kengash paneli, venture portfeli, tashkiliy tuzilma."""

    def test_ranks_migrated_and_admin_is_technical(self):
        r = {e: db.q1("SELECT rank FROM users WHERE email=?", (e,))["rank"] for e in USERS.values()}
        self.assertEqual((r[USERS["executive"]], r[USERS["head"]], r[USERS["member"]], r[USERS["admin"]]), (1, 2, 4, None))
        self.assertEqual(db.q1("SELECT COUNT(*) c FROM seats")["c"], 14)

    def test_menu_by_rank(self):
        _, html, _ = Client(USERS["member"]).get("/")
        # Jamoaga hozircha faqat 6 ta tayyor bo'lim; qolganlari - faqat Founder/CEO va adminga
        nav = re.search(r'<nav.*?</nav>', html, re.S).group(0)
        for h in ("/calendar", "/tasks/my", "/messenger", "/users", "/tasks/archive"):
            self.assertIn(f'href="{h}"', nav)
        for h in ("/sales", "/council", "/retainers", "/departments", "/org"):
            self.assertNotIn(f'href="{h}"', nav)
        _, html, _ = Client(USERS["head"]).get("/")
        nav = re.search(r'<nav.*?</nav>', html, re.S).group(0)
        self.assertNotIn('href="/sales"', nav)
        _, html, _ = Client(USERS["admin"]).get("/")
        nav = re.search(r'<nav.*?</nav>', html, re.S).group(0)
        for h in ("/sales", "/retainers", "/money", "/council", "/org"):
            self.assertIn(f'href="{h}"', nav)
        self.assertEqual(Client(USERS["member"]).get("/council")[0], 403)
        self.assertEqual(Client(USERS["head"]).get("/council")[0], 200)

    def test_lead_owner_rules(self):
        c = Client(USERS["member"])
        st, html, _ = c.post("/sales/leads/new", {"source": "instagram", "contact": "@test_v2_lead", "need": "Sayt", "value": "1000000",
                                                  "stage": "new", "owner": str(uid(USERS["head"]))})
        self.assertEqual(st, 200)                                   # mutaxassis boshqani mas'ul qila olmaydi
        st, _, _ = c.post("/sales/leads/new", {"source": "instagram", "contact": "@test_v2_lead", "need": "Sayt", "value": "1000000",
                                               "stage": "new", "owner": str(uid(USERS["member"]))})
        self.assertEqual(st, 302)
        lead = db.q1("SELECT * FROM leads WHERE contact='@test_v2_lead'")
        self.assertEqual(lead["owner_id"], uid(USERS["member"]))
        _, html, _ = Client("madina@mcompany.uz").get("/sales/leads")
        self.assertNotIn("@test_v2_lead", html)                     # boshqa mutaxassis ko'rmaydi
        self.assertEqual(Client("madina@mcompany.uz").get(f"/sales/leads/{lead['id']}")[0], 403)

    def test_deal_over_discount_goes_to_founder_and_cannot_be_won(self):
        c = Client(USERS["head"])
        st, _, loc = c.post("/sales/deals/new", {"title": "V2 chegirmali bitim", "offer": "website", "value": "10000000", "discount": "30",
                                                 "margin": "55", "stage": "won", "owner": str(uid(USERS["head"]))})
        self.assertEqual(st, 302)
        d = db.q1("SELECT * FROM deals WHERE title='V2 chegirmali bitim'")
        self.assertNotEqual(d["stage"], "won")
        a = db.q1("SELECT * FROM approvals WHERE id=?", (d["approval_id"],))
        self.assertEqual((a["kind"], a["approver"], a["status"]), ("discount", "founder", "pending"))
        self.assertEqual(Client(USERS["admin"]).post(f"/money/approvals/{a['id']}", {"decision": "approve"})[0], 403)   # admin tasdiqlamaydi
        self.assertEqual(Client(USERS["executive"]).post(f"/money/approvals/{a['id']}", {"decision": "approve"})[0], 302)
        self.assertTrue(db.q1("SELECT 1 FROM decisions WHERE approval_id=?", (a["id"],)))   # qarorlar jurnaliga yozildi
        form = {"title": d["title"], "offer": "website", "value": "10000000", "discount": "30", "margin": "55", "stage": "won",
                "owner": str(uid(USERS["head"]))}
        self.assertEqual(c.post(f"/sales/deals/{d['id']}", form)[0], 302)
        self.assertEqual(db.q1("SELECT stage FROM deals WHERE id=?", (d["id"],))["stage"], "won")

    def test_only_founder_edits_prices(self):
        self.assertEqual(Client(USERS["head"]).post("/sales/packages", {"name": "X", "offer": "crm", "price": "1"})[0], 403)
        self.assertEqual(Client(USERS["executive"]).post("/sales/packages", {"name": "V2 paket", "offer": "crm", "price": "5000000",
                                                                              "is_active": "1"})[0], 302)

    def test_payment_routing_by_threshold(self):
        c = Client(USERS["head"])
        tech = str(did("tech"))
        base = {"direction": "out", "category": "tools", "method": "card", "date": db.today(), "unit": tech}
        self.assertEqual(c.post("/money/new", {**base, "amount": "1000000", "note": "V2 kichik"})[0], 302)
        self.assertEqual(c.post("/money/new", {**base, "amount": "7000000", "note": "V2 katta"})[0], 302)
        small = db.q1("SELECT * FROM transactions WHERE note='V2 kichik'")
        big = db.q1("SELECT * FROM transactions WHERE note='V2 katta'")
        self.assertEqual((small["status"], big["status"]), ("pending", "pending"))
        self.assertEqual(db.q1("SELECT approver FROM approvals WHERE id=?", (small["approval_id"],))["approver"], "coo")
        self.assertEqual(db.q1("SELECT approver FROM approvals WHERE id=?", (big["approval_id"],))["approver"], "founder")
        # boshliq boshqa birlikka kirita olmaydi
        st, html, _ = c.post("/money/new", {**base, "unit": str(did("media")), "amount": "1000", "note": "V2 begona"})
        self.assertEqual(st, 200)
        self.assertEqual(Client(USERS["member"]).get("/money/new")[0], 403)
        Client(USERS["executive"]).post(f"/money/approvals/{big['approval_id']}", {"decision": "approve"})
        self.assertEqual(db.q1("SELECT status FROM transactions WHERE id=?", (big["id"],))["status"], "posted")

    def test_grant_needs_venture_and_is_not_revenue(self):
        from app import money as M
        c = Client(USERS["executive"])
        base = {"direction": "in", "category": "grant", "method": "bank", "date": db.today(), "amount": "50000000", "note": "V2 grant"}
        st, html, _ = c.post("/money/new", base)
        self.assertEqual(st, 200)
        self.assertIn("flash err", html)
        before = M.revenue(M.month_of())
        v = db.q1("SELECT id FROM ventures WHERE code='fpv'")["id"]
        self.assertEqual(c.post("/money/new", {**base, "venture": str(v)})[0], 302)
        self.assertEqual(M.revenue(M.month_of()), before)

    def test_money_request_goes_to_approvals(self):
        self.assertEqual(Client(USERS["member"]).get("/requests/new?kind=money")[0], 403)   # oddiy xodim - yo'q
        self.assertNotIn("kind=money", Client(USERS["member"]).get("/requests/new")[1])
        c = Client(USERS["head"])
        st, _, loc = c.post("/requests/new", {"kind": "money", "from": str(did("tech")), "to": str(did("finance")), "title": "V2 noutbuk",
                                              "amount": "9000000", "priority": "normal"})
        self.assertEqual(st, 302)
        r = db.q1("SELECT * FROM requests WHERE title='V2 noutbuk'")
        self.assertEqual((r["kind"], r["amount"]), ("money", 9000000))
        a = db.q1("SELECT * FROM approvals WHERE id=?", (r["approval_id"],))
        self.assertEqual((a["kind"], a["approver"]), ("money_request", "founder"))
        Client(USERS["executive"]).post(f"/money/approvals/{a['id']}", {"decision": "reject"})
        self.assertEqual(db.q1("SELECT status FROM requests WHERE id=?", (r["id"],))["status"], "rejected")

    def test_core_ventures_max_three(self):
        c = Client(USERS["executive"])
        v = db.q1("SELECT * FROM ventures WHERE code='falco'") or db.q1("SELECT * FROM ventures WHERE venture_class!='core' LIMIT 1")
        st, html, _ = c.post(f"/ventures/{v['id']}/review", {"result": "core"})
        self.assertEqual(st, 302)
        self.assertNotEqual(db.q1("SELECT venture_class FROM ventures WHERE id=?", (v["id"],))["venture_class"], "core")
        self.assertEqual(db.q1("SELECT COUNT(*) c FROM ventures WHERE venture_class='core'")["c"], 3)
        self.assertEqual(Client(USERS["head"]).post(f"/ventures/{v['id']}/review", {"result": "pause"})[0], 403)

    def test_org_only_founder_edits_and_decisions(self):
        s = db.q1("SELECT * FROM seats WHERE code='product_lead'")
        form = {"name": s["name"], "status": "working", "rank": "3", "owner": str(uid("otabek@mcompany.uz")), "roles": "Paket mahsulot\nRoadmap"}
        self.assertEqual(Client(USERS["head"]).post(f"/org/seats/{s['id']}", form)[0], 403)
        self.assertEqual(Client(USERS["executive"]).post(f"/org/seats/{s['id']}", form)[0], 302)
        self.assertEqual(db.q1("SELECT owner_id FROM seats WHERE id=?", (s["id"],))["owner_id"], uid("otabek@mcompany.uz"))
        self.assertEqual(db.q1("SELECT COUNT(*) c FROM seat_roles WHERE seat_id=?", (s["id"],))["c"], 2)
        self.assertEqual(Client(USERS["member"]).get("/org/decisions")[0], 403)
        self.assertEqual(Client(USERS["head"]).post("/org/decisions", {"text": "V2 qaror: narxlar yangilanadi"})[0], 302)
        db.ex("UPDATE seats SET owner_id=NULL, status='vacant' WHERE id=?", (s["id"],))
        db.ex("UPDATE users SET rank=4 WHERE email='otabek@mcompany.uz'")

    def test_kpi_and_pay(self):
        from app.views_org import kpi_score
        self.assertEqual(kpi_score({"target": 100, "actual": 60}, 0), (60, 0.0))       # 70% dan past - bonus yo'q
        self.assertEqual(kpi_score({"target": 100, "actual": 150}, 0)[1], 1.2)         # savdo emas - 120% chegarasi
        self.assertEqual(kpi_score({"target": 100, "actual": 150}, 1)[1], 1.5)         # savdo - cheksiz
        self.assertEqual(Client(USERS["member"]).get("/org/pay")[0], 200)
        _, html, _ = Client(USERS["member"]).get("/org/pay")
        self.assertNotIn("Madina Qodirova", html)                                      # faqat o'ziniki

    def test_v2_reminders_run(self):
        from app import reminders
        from datetime import datetime
        n = reminders.run_v2(datetime(2030, 1, 7, 12, 0))   # dushanba, ish vaqti
        self.assertGreaterEqual(n, 1)                        # boshliqlarning haftalik hisobotlari yo'q
        self.assertEqual(reminders.run_v2(datetime(2030, 1, 7, 12, 5)), 0)   # takror yubormaydi

    def test_v2_pages_open(self):
        c = Client(USERS["executive"])
        for p in ("/sales", "/sales/leads", "/sales/clients", "/sales/packages", "/sales/deals/new", "/retainers", "/money", "/money/new",
                  "/money/approvals", "/money/rules", "/council", "/council?all=1", "/council/reports", "/org", "/org/roles", "/org/kpi",
                  "/org/pay", "/org/decisions", "/reports"):
            self.assertEqual(c.get(p)[0], 200, p)



class AddColumnDialogTest(unittest.TestCase):
    """Doska: "Ustun qo'shish" oynasi - nom, tur, rasm, tavsif, muddat, eslatma, mas'ul."""

    def test_dialog_and_full_column(self):
        b = db.q1("SELECT * FROM boards WHERE name='Falco Tasks'")
        a = Client("sevara@mcompany.uz")          # doska egasi (Falco boshlig'i)
        _, html, _ = a.get(f"/boards/{b['id']}")
        self.assertIn('<dialog class="modal" id="addcol"', html)
        for f in ('name="title"', 'name="type"', 'name="image"', 'name="description"', 'name="deadline"', 'name="notify"', 'name="assignee"'):
            self.assertIn(f, html)
        sevara = uid("javohir@mcompany.uz")        # Falco xodimi
        st, _, _ = a.post_files(f"/boards/{b['id']}/columns", {"title": "V2 Ustun", "type": "in_review", "description": "Mijoz tekshiradi",
                                                                "deadline": "2030-01-10", "notify": "1", "assignee": str(sevara)},
                                [("image", "ustun.png", PNG)])
        self.assertEqual(st, 302)
        c = db.q1("SELECT * FROM board_columns WHERE title='V2 Ustun'")
        self.assertEqual((c["description"], c["deadline"], c["notify"], c["assignee_id"]), ("Mijoz tekshiradi", "2030-01-10", 1, sevara))
        self.assertTrue(db.q1("SELECT 1 FROM attachments WHERE entity='column' AND entity_id=?", (c["id"],)))
        self.assertTrue(db.q1("SELECT 1 FROM notifications WHERE user_id=? AND link=?", (sevara, f"/boards/{b['id']}")))
        _, html, _ = a.get(f"/boards/{b['id']}")
        self.assertIn("Mijoz tekshiradi", html)
        # Doskadagi bo'limlarga a'zo bo'lmagan odamni mas'ul qilib bo'lmaydi
        st, _, loc = a.post(f"/boards/{b['id']}/columns", {"title": "V2 Begona", "type": "assigned", "assignee": str(uid("admin@mcompany.uz"))})
        self.assertIn("add=col", loc)
        self.assertFalse(db.q1("SELECT 1 FROM board_columns WHERE title='V2 Begona'"))
        # Rasm boshqa doska ko'rmaydigan odamga berilmaydi
        tok = db.q1("SELECT token FROM attachments WHERE entity='column' AND entity_id=?", (c["id"],))["token"]
        self.assertEqual(Client("malika@mcompany.uz").get(f"/files/{tok}")[0], 404)   # Sales - doskada yo'q
        db.ex("DELETE FROM board_columns WHERE id=?", (c["id"],))


class HeadRequestTest(unittest.TestCase):
    def test_head_like_get_without_body(self):
        from io import BytesIO
        out = {}

        def sr(status, headers):
            out["status"] = status
        body = b"".join(application({"REQUEST_METHOD": "HEAD", "PATH_INFO": "/login", "QUERY_STRING": "", "HTTP_HOST": "localhost",
                                      "wsgi.input": BytesIO(b""), "REMOTE_ADDR": "127.0.0.1", "SERVER_NAME": "localhost",
                                      "SERVER_PORT": "80", "wsgi.url_scheme": "http"}, sr))
        self.assertTrue(out["status"].startswith("200"))
        self.assertEqual(body, b"")

class RoutesSmokeTest(unittest.TestCase):
    """Har bir rol bilan har bir sahifa: 500 xato yo'q; kirmagan foydalanuvchi faqat ochiq sahifalarni ko'radi."""

    PUBLIC = {"/login", "/login/approve", "/login/approve/status", "/login/approve/finish", "/robots.txt", "/sitemap.xml", "/.well-known/security.txt", "/favicon.ico", "/manifest.webmanifest"}

    def _urls(self):
        from app.web import ROUTES
        ids = {"did": "SELECT id FROM departments", "uid": "SELECT id FROM users", "rid": "SELECT id FROM requests",
               "tid": "SELECT id FROM tasks", "vid": "SELECT id FROM ventures", "aid": "SELECT id FROM dept_apps",
               "eid": "SELECT id FROM calendar_events", "fid": "SELECT id FROM feedback", "bid": "SELECT id FROM boards",
               "token": "SELECT token id FROM attachments"}
        out = set()
        for rx, methods, fn, login in ROUTES:
            if "GET" not in methods:
                continue
            p = rx.pattern.strip("^$").replace("\\.", ".")
            names = re.findall(r"\(\?P<(\w+)>[^)]*\)", p)
            if not names:
                out.add(p)
            elif names[0] in ids:
                for r in db.q(ids[names[0]] + " LIMIT 4"):
                    out.add(re.sub(r"\(\?P<\w+>[^)]*\)", str(r["id"]), p))
        return out | {"/calendar?view=year", "/calendar?f=d", "/calendar?list=year&q=a", "/users?tab=activity", "/requests?box=all"}

    def test_no_server_errors_for_any_role(self):
        urls = sorted(self._urls())
        for email in ("admin@mcompany.uz", "ceo@mcompany.uz", "jasur@mcompany.uz", "bekzod@mcompany.uz", "madina@mcompany.uz"):
            c = Client(email)
            for u in urls:
                st, _, _ = c.get(u)
                self.assertLess(st, 500, f"{email} {u}")

    def test_anonymous_redirected_to_login(self):
        for u in sorted(self._urls()):
            st, _, loc = Client().get(u)
            if u.split("?")[0] in ("/register", "/register/done", "/calendar/ledger"):
                self.assertEqual(st, 404, u)                 # MOS 2.0: ro'yxatdan o'tish o'chirilgan
            elif u.split("?")[0] in self.PUBLIC:
                self.assertLess(st, 400, u)
            else:
                self.assertEqual(st, 302, u)
                self.assertTrue(loc.startswith("/login"), u)


class HardeningTest(unittest.TestCase):
    """Qo'shimcha himoya: SEO fayllari, noindex, Origin, proksi sarlavhalari, ruxsat etilgan hostlar, .env."""

    def test_robots_sitemap_security_txt(self):
        st, body, _ = Client().get("/robots.txt")
        self.assertEqual(st, 200)
        self.assertIn("Disallow: /\n", body)
        self.assertNotIn("Allow:", body)
        st, body, _ = Client().get("/sitemap.xml")
        self.assertNotIn("<loc>", body)
        st, body, _ = Client().get("/.well-known/security.txt")
        self.assertIn("Contact:", body)
        self.assertIn("Expires:", body)

    def test_internal_pages_noindex(self):
        c = Client(USERS["member"])
        _, html, _ = c.get("/")
        self.assertEqual(c.last_headers.get("X-Robots-Tag"), "noindex, nofollow")
        self.assertIn('name="robots" content="noindex', html)
        p = Client()
        p.get("/login")
        self.assertEqual(p.last_headers.get("X-Robots-Tag"), "noindex, nofollow")      # MOS 2.0: ochiq yuz yo'q
        self.assertIn("Cross-Origin-Resource-Policy", p.last_headers)

    def test_cross_origin_post_blocked(self):
        c = Client(USERS["member"])
        c.extra = {"HTTP_ORIGIN": "https://evil.example"}
        self.assertEqual(c.post("/lang", {"lang": "ru"})[0], 403)
        c.extra = {"HTTP_SEC_FETCH_SITE": "cross-site"}
        self.assertEqual(c.post("/lang", {"lang": "ru"})[0], 403)
        c.extra = {"HTTP_ORIGIN": "http://localhost"}
        self.assertEqual(c.post("/lang", {"lang": "uz"})[0], 302)

    def test_proxy_headers_ignored_unless_trusted(self):
        from app import config
        from app.web import Request
        env = {"REQUEST_METHOD": "GET", "PATH_INFO": "/", "REMOTE_ADDR": "1.2.3.4", "HTTP_X_REAL_IP": "9.9.9.9",
               "HTTP_HOST": "localhost", "HTTP_X_FORWARDED_HOST": "evil.example"}
        r = Request(env)
        self.assertEqual((r.ip, r.host), ("1.2.3.4", "localhost"))
        config.TRUST_PROXY = True
        try:
            r = Request(env)
            self.assertEqual((r.ip, r.host), ("9.9.9.9", "evil.example"))
        finally:
            config.TRUST_PROXY = False

    def test_allowed_hosts(self):
        from app import config
        config.ALLOWED_HOSTS = [".mcompany.uz", "localhost"]
        try:
            self.assertEqual(Client().get("/login", host="evil.example")[0], 400)
            self.assertEqual(Client().get("/login", host="media.mcompany.uz")[0], 200)
            self.assertEqual(Client().get("/login", host="localhost:8000")[0], 200)
        finally:
            config.ALLOWED_HOSTS = []

    def test_company_timezone(self):
        """Vaqt server mintaqasidan emas, 'timezone' sozlamasidan olinadi."""
        from datetime import datetime, timedelta, timezone
        old = db.setting("timezone")
        try:
            for val, off in (("+05:00", 5), ("UTC", 0), ("UTC-3", -3), ("Bad/Zone", 5)):
                db.ex("UPDATE settings SET value=? WHERE key='timezone'", (val,))
                expect = datetime.now(timezone(timedelta(hours=off))).replace(tzinfo=None)
                self.assertLess(abs((db.local_now() - expect).total_seconds()), 5, val)
        finally:
            db.ex("UPDATE settings SET value=? WHERE key='timezone'", (old,))

    def test_removed_sections_are_gone(self):
        c = Client(USERS["member"])
        for p in ("/time", "/attendance"):
            self.assertEqual(c.get(p)[0], 404, p)
        _, html, _ = c.get("/")
        self.assertNotIn('href="/time"', html)
        self.assertNotIn('href="/attendance"', html)

    def test_env_file_and_setting_override(self):
        from app import config
        path = os.path.join(_TMP, "test.env")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write('# izoh\nMOS_TEST_A="qiymat bor"\nexport MOS_TEST_B=2  # izoh\nMOS_SET_CURRENCY=USD\n')
        config.load_env(path)
        try:
            self.assertEqual((config.get("MOS_TEST_A"), config.get_int("MOS_TEST_B")), ("qiymat bor", 2))
            self.assertEqual(db.setting("currency"), "USD")
            _, html, _ = Client("admin@mcompany.uz").get("/admin/settings")
            self.assertIn("MOS_SET_CURRENCY", html)
        finally:
            for k in ("MOS_TEST_A", "MOS_TEST_B", "MOS_SET_CURRENCY"):
                os.environ.pop(k, None)
        self.assertNotEqual(db.setting("currency"), "USD")


# ----------------------------------------------------------------------------------------------
#  Hisobot: har bir rol har bir ekranda nimani ko'radi
# ----------------------------------------------------------------------------------------------
SCREENS = [
    ("Bosh sahifa", "/"),
    ("Kalendar", "/calendar"),
    ("Messenger", "/messenger"),
    ("Messenger: kelgan fikrlar", "/messenger/inbox"),
    ("Bo'limlar", "/departments"),
    ("M Tech sahifasi", "/departments/{tech}"),
    ("Media sahifasi", "/departments/{media}"),
    ("Xodimlar", "/users"),
    ("Arizalar", "/requests"),
    ("Yangi ariza", "/requests/new"),
    ("Vazifalar: loyihalar", "/tasks"),
    ("Vazifalar: barchasi", "/tasks/all"),
    ("Loyiha: Falco", "/ventures/1"),
    ("Hisobotlar", "/reports"),
    ("Tizimlar (portal)", "/apps"),
    ("Falco OS ni ochish (SSO)", "/apps/1/open"),
    ("Admin: Audit", "/admin/audit"),
    ("Admin: Sozlamalar", "/admin/settings"),
]


class BadNumberTest(unittest.TestCase):
    """inf, nan, 1e400 va juda katta sonlar bazaga yozilmasin va sahifalarni yiqitmasin."""

    BAD = ("inf", "-inf", "nan", "Infinity", "1e400", "99999999999999999999", "1" * 30)

    def test_parsers(self):
        from app.web import finite_float, safe_int
        for v in self.BAD:
            self.assertEqual(finite_float(v, 0.0), 0.0, v)
            self.assertIsNone(safe_int(v), v)
        self.assertEqual(finite_float("1500.5", 0.0), 1500.5)
        self.assertEqual(safe_int(" 42 "), 42)

    def test_money_and_requests_survive_bad_amounts(self):
        head, member, ceo = Client(USERS["head"]), Client(USERS["member"]), Client(USERS["executive"])
        tech = str(did("tech"))
        base = {"direction": "out", "category": "tools", "method": "card", "date": db.today(), "unit": tech}
        for i, v in enumerate(self.BAD):
            st, _, _ = head.post("/money/new", {**base, "amount": v, "note": f"BAD{i}"})
            self.assertNotEqual(st, 500, v)
            st, _, _ = member.post("/requests/new", {"kind": "money", "from": tech, "to": str(did("finance")),
                                                     "title": f"BADREQ{i}", "amount": v, "priority": "normal"})
            self.assertNotEqual(st, 500, v)
        for row in db.q("SELECT amount FROM transactions"):
            self.assertTrue(row["amount"] is None or abs(float(row["amount"])) < 1e16)
        for p in ("/council", "/money", "/money/approvals", "/requests"):
            self.assertNotEqual(ceo.get(p)[0], 500, p)


class ThemeTest(unittest.TestCase):
    def test_dark_by_default_light_by_choice(self):
        c = Client(USERS["member"])
        st, html, _ = c.get("/")
        self.assertEqual(st, 200)
        self.assertIn("data-theme-toggle", html)
        self.assertIn('data-theme="dark"', html)                 # MOS 2.0: standart - qorong'u
        c.cookies["mos_theme"] = "light"
        self.assertIn('data-theme="light"', c.get("/")[1])
        c.cookies["mos_theme"] = "<script>"
        html = c.get("/")[1]
        self.assertNotIn("data-theme=\"<", html)
        self.assertIn('data-theme="dark"', html)
        anon = Client()
        anon.cookies["mos_theme"] = "light"
        self.assertIn('data-theme="light"', anon.get("/login")[1])


class TelegramBotTest(unittest.TestCase):
    """MOS 2.0 boti: ulash, qurilmani tasdiqlash (raqamni moslashtirish), Men emasman, bildirishnomalar, ritmlar.
    Asosiy talab: ma'lumot va tasdiq tugmalari faqat egasiga ishlaydi."""

    @classmethod
    def setUpClass(cls):
        from app import telegram
        from app.web import hash_password
        cls.tg = telegram
        cls.sent = []
        cls._orig = (telegram._api, telegram._send_async)

        def fake_api(method, payload=None, timeout=10):
            payload = payload or {}
            if method == "getMe":
                return {"username": "mos_test_bot"}
            if method == "sendMessage":
                cls.sent.append((str(payload["chat_id"]), payload["text"], payload.get("reply_markup")))
                return {"message_id": len(cls.sent)}
            if method == "editMessageText":
                cls.sent.append((str(payload["chat_id"]), "EDIT:" + payload["text"], None))
            return True
        telegram._api = fake_api
        telegram._send_async = lambda chat, text, markup=None: fake_api("sendMessage", {"chat_id": chat, "text": text, "reply_markup": markup})
        telegram._state["username"] = ""
        db.ex("UPDATE settings SET value=? WHERE key='telegram_bot_token'", ("123456:" + "A" * 35,))
        db.ex("UPDATE settings SET value='linked' WHERE key='device_approval'")
        cls.uids, cls.emails = {}, {}
        for key in ("a", "b"):
            email = f"tg.{key}@mcompany.uz"
            cls.emails[key] = email
            cls.uids[key] = db.ex("""INSERT INTO users(full_name, email, role, hourly_cost, lang, is_active, password_hash, created_at)
                                     VALUES (?,?,?,?,?,?,?,?)""", (f"Sinov {key.upper()}", email, "member", 0, "uz", 1,
                                                                    hash_password(seed.DEMO_PASSWORD), db.now()))

    @classmethod
    def tearDownClass(cls):
        cls.tg._api, cls.tg._send_async = cls._orig
        db.ex("UPDATE settings SET value='' WHERE key='telegram_bot_token'")
        for uid in cls.uids.values():
            db.ex("UPDATE users SET is_active=0, telegram_chat_id='', tg_linked_at=NULL WHERE id=?", (uid,))

    def setUp(self):
        self.sent.clear()

    # ---- yordamchilar ----
    @staticmethod
    def msg(chat_id, text, kind="private", from_id=None):
        return {"update_id": 1, "message": {"chat": {"id": chat_id, "type": kind}, "from": {"id": from_id or chat_id, "is_bot": False},
                                             "text": text}}

    @staticmethod
    def press(chat_id, data, from_id=None, mid=1):
        return {"update_id": 2, "callback_query": {"id": "cq", "data": data, "from": {"id": from_id or chat_id},
                                                   "message": {"message_id": mid, "chat": {"id": chat_id, "type": "private"}}}}

    def link_token(self, c, action="/me/telegram", data=None):
        st, html, loc = c.post(action, data or {"action": "link"})
        self.assertEqual((st, loc), (200, ""))
        self.assertEqual(c.last_headers.get("Cache-Control"), "no-store")
        m = re.search(r'href="https://t\.me/mos_test_bot\?start=([A-Za-z0-9_-]+)"', html)
        self.assertTrue(m, "havola topilmadi")
        return m.group(1)

    def link(self, key, chat_id):
        self.tg.handle_update(self.msg(chat_id, "/start " + self.link_token(Client(self.emails[key]))))

    def chat_of(self, key):
        return db.q1("SELECT telegram_chat_id FROM users WHERE id=?", (self.uids[key],))["telegram_chat_id"]

    def browser_login(self, key, ip="10.1.1.1"):
        c = Client()
        c.ip = ip
        c.get("/login")
        st, _, loc = c.post("/login", {"email": self.emails[key], "password": seed.DEMO_PASSWORD, "csrf": c.cookies["mos_pre"]}, csrf=False)
        return c, st, loc

    def approval_msg(self, chat):
        msgs = [x for x in self.sent if x[0] == str(chat) and x[1].startswith("Yangi kirish so'rovi")]
        self.assertTrue(msgs, "tasdiq so'rovi kelmadi")
        return msgs[-1]

    def page_number(self, c):
        _, html, _ = c.get("/login/approve")
        return int(re.search(r'class="approve-num".*?<b>(\d+)</b>', html, re.S).group(1))

    # ---- testlar ----
    def test_01_linking_is_one_time_private_unique(self):
        for k in ("a", "b"):
            db.ex("UPDATE users SET telegram_chat_id='', tg_linked_at=NULL WHERE id=?", (self.uids[k],))
        token = self.link_token(Client(self.emails["a"]))
        self.assertIsNone(self.tg.handle_update(self.msg(-500, "/start " + token, kind="group", from_id=7001)))
        self.assertEqual(self.chat_of("a"), "")
        reply = self.tg.handle_update(self.msg(7001, "/start " + token))
        self.assertIn("MOS hisobingiz ulandi. Endi kirish so'rovlari shu yerga keladi.", reply)
        self.assertEqual(self.chat_of("a"), "7001")
        self.assertIn("eskirgan", self.tg.handle_update(self.msg(7002, "/start " + token)))      # bir martalik
        # admin taklif havolasi (24 soat), bitta chat - bitta xodim
        admin = Client(USERS["admin"])
        inv = self.link_token(admin, f"/users/{self.uids['b']}/telegram", {"action": "invite"})
        lk = db.q1("SELECT expires_at FROM tg_links WHERE user_id=?", (self.uids["b"],))
        self.assertGreater(lk["expires_at"] - time.time(), 23 * 3600)
        self.assertIn("boshqa xodimga", self.tg.handle_update(self.msg(7001, "/start " + inv)))
        self.assertEqual(self.chat_of("b"), "")
        self.link("b", 7002)
        self.assertEqual(self.chat_of("b"), "7002")
        # oddiy xodim taklif havolasi yarata olmaydi
        self.assertEqual(Client(USERS["member"]).post(f"/users/{self.uids['b']}/telegram", {"action": "invite"})[0], 403)

    def test_02_bot_answers_only_staff_without_emoji(self):
        self.assertEqual(self.tg.handle_update(self.msg(9999, "salom")), "Bu bot faqat M Company xodimlari uchun.")
        self.assertEqual(self.tg.handle_update(self.msg(9999, "/bugun")), "Bu bot faqat M Company xodimlari uchun.")
        today = self.tg.handle_update(self.msg(7001, "/bugun"))
        self.assertTrue(today.startswith("Bugun: "))
        self.assertIn("/bugun", self.tg.handle_update(self.msg(7001, "/yordam")))
        for _, text, _ in self.sent:
            self.assertNotIn("!", text)
            self.assertFalse(re.search("[\U0001F300-\U0001FAFF☀-➿]", text), text)

    def test_03_new_device_needs_number_match(self):
        c, st, loc = self.browser_login("a")
        self.assertEqual(loc, "/login/approve")
        self.assertNotIn("mos_session", c.cookies)                        # parol yetmaydi
        chat, text, kb = self.approval_msg(7001)
        self.assertFalse([x for x in self.sent if x[0] != "7001"])        # so'rov faqat egasiga
        nums = [b["text"] for b in kb["inline_keyboard"][0]]
        self.assertEqual(len(set(nums)), 3)
        self.assertEqual(kb["inline_keyboard"][1][0]["text"], "Men emasman")
        n = self.page_number(c)
        self.assertIn(f"{n:02d}", nums)
        lid = int(kb["inline_keyboard"][1][0]["callback_data"].split(":")[1])
        # boshqa chat (Bob) tugmani bosa olmaydi
        self.assertIsNone(self.tg.handle_update(self.press(7002, f"lr:{lid}:{n:02d}")))
        self.assertEqual(json.loads(c.get("/login/approve/status")[1])["status"], "pending")
        self.assertEqual(self.tg.handle_update(self.press(7001, f"lr:{lid}:{n:02d}")), "approved")
        self.assertEqual(json.loads(c.get("/login/approve/status")[1])["status"], "approved")
        st, _, loc = c.get("/login/approve/finish")
        self.assertTrue(loc.startswith("/welcome"))
        st, html, _ = c.get(loc)
        self.assertEqual(st, 200)
        self.assertIn("Xush kelibsiz, Sinov", html)
        self.assertIn("Bugungi ishingiz tayyor.", html)
        # finish bir martalik
        self.assertNotEqual(Client().get("/login/approve/finish")[2], loc)
        # o'sha brauzer (qurilma) 7 kun Telegram'siz kiradi
        self.sent.clear()
        c.post("/logout", {})
        c.get("/login")
        st, _, loc = c.post("/login", {"email": self.emails["a"], "password": seed.DEMO_PASSWORD, "csrf": c.cookies["mos_pre"]}, csrf=False)
        self.assertTrue(loc.startswith("/welcome"))
        self.assertFalse([x for x in self.sent if x[1].startswith("Yangi kirish")])
        # boshqa brauzer - yana so'rov
        _, _, loc = self.browser_login("a", "10.2.2.2")
        self.assertEqual(loc, "/login/approve")

    def test_04_wrong_number_rejects(self):
        c, _, _ = self.browser_login("a", "10.3.3.3")
        _, _, kb = self.approval_msg(7001)
        n = self.page_number(c)
        wrong = next(b["callback_data"] for b in kb["inline_keyboard"][0] if int(b["text"]) != n)
        self.assertEqual(self.tg.handle_update(self.press(7001, wrong)), "rejected")
        self.assertEqual(c.get("/login/approve")[2], "/login?err=auth.rejected")
        self.assertNotIn("mos_session", c.cookies)

    def test_05_not_me_blocks_and_alerts(self):
        c, _, _ = self.browser_login("a", "10.4.4.4")
        _, _, kb = self.approval_msg(7001)
        no = kb["inline_keyboard"][1][0]["callback_data"]
        self.sent.clear()
        db.ex("UPDATE users SET telegram_chat_id='8001', tg_linked_at=? WHERE email='ceo@mcompany.uz'", (db.now(),))
        self.assertEqual(self.tg.handle_update(self.press(7001, no)), "denied")
        self.assertEqual(c.get("/login/approve")[2], "/login?err=auth.denied")
        alert = [x for x in self.sent if x[0] == "8001"]
        self.assertTrue(alert and "Sinov A" in alert[0][1] and "Men emasman" in alert[0][1])
        self.assertTrue(db.q1("SELECT 1 FROM notifications WHERE user_id=(SELECT id FROM users WHERE email='ceo@mcompany.uz') AND text LIKE 'Xavfsizlik:%'"))
        r = db.q1("SELECT * FROM login_requests WHERE user_id=? ORDER BY id DESC", (self.uids["a"],))
        self.assertEqual(r["status"], "denied")
        self.assertTrue(db.q1("SELECT revoked_at FROM devices WHERE id=?", (r["device_id"],))["revoked_at"])
        self.assertTrue(db.q1("SELECT 1 FROM audit_log WHERE after_json LIKE '%login_denied%'"))
        # yopilgan so'rovni qayta bosib bo'lmaydi
        self.assertEqual(self.tg.handle_update(self.press(7001, no)), "closed")
        db.ex("UPDATE users SET telegram_chat_id='', tg_linked_at=NULL WHERE email='ceo@mcompany.uz'")

    def test_06_request_expires_after_two_minutes(self):
        c, _, _ = self.browser_login("a", "10.5.5.5")
        _, _, kb = self.approval_msg(7001)
        n = self.page_number(c)
        db.ex("UPDATE login_requests SET created_at=created_at-130 WHERE status='pending'")
        self.assertEqual(json.loads(c.get("/login/approve/status")[1])["status"], "expired")
        self.assertEqual(c.get("/login/approve")[2], "/login?err=auth.expired")
        self.assertIn("muddati tugadi", Client().get("/login?err=auth.expired")[1])
        lid = kb["inline_keyboard"][1][0]["callback_data"].split(":")[1]
        self.assertEqual(self.tg.handle_update(self.press(7001, f"lr:{lid}:{n:02d}")), "closed")

    def test_07_required_mode_blocks_unlinked(self):
        db.ex("UPDATE users SET telegram_chat_id='', tg_linked_at=NULL WHERE id=?", (self.uids["b"],))
        db.ex("UPDATE settings SET value='required' WHERE key='device_approval'")
        c, st, loc = self.browser_login("b", "10.6.6.6")
        self.assertEqual(st, 200)
        self.assertNotIn("mos_session", c.cookies)
        db.ex("UPDATE settings SET value='linked' WHERE key='device_approval'")
        c, st, loc = self.browser_login("b", "10.6.6.7")
        self.assertTrue(loc.startswith("/welcome"))                       # o'tish davri: ulanmagan - parol bilan
        self.link("b", 7002)

    def test_08_admin_logout_everywhere(self):
        c, _, _ = self.browser_login("b", "10.7.7.7")
        _, _, kb = self.approval_msg(7002)
        n = self.page_number(c)
        lid = kb["inline_keyboard"][1][0]["callback_data"].split(":")[1]
        self.tg.handle_update(self.press(7002, f"lr:{lid}:{n:02d}"))
        c.get("/login/approve/finish")
        self.assertEqual(c.get("/")[0], 200)
        Client(USERS["admin"]).post(f"/users/{self.uids['b']}/telegram", {"action": "logout_all"})
        self.assertEqual(c.get("/")[0], 302)
        c.get("/login")
        st, _, loc = c.post("/login", {"email": self.emails["b"], "password": seed.DEMO_PASSWORD, "csrf": c.cookies["mos_pre"]}, csrf=False)
        self.assertEqual(loc, "/login/approve")                           # qurilma qayta tasdiq talab qiladi

    def test_09_notifications_only_to_owner(self):
        db.notify(self.uids["a"], "Sinov xabari A", "/tasks")
        db.notify(self.uids["b"], "Sinov xabari B", "/tasks")
        self.assertTrue([x for x in self.sent if x[0] == "7001" and x[1] == "Sinov xabari A"])
        self.assertTrue([x for x in self.sent if x[0] == "7002" and x[1] == "Sinov xabari B"])
        self.assertFalse([x for x in self.sent if x[0] == "7001" and "B" in x[1]])
        db.ex("UPDATE users SET is_active=0 WHERE id=?", (self.uids["b"],))
        self.sent.clear()
        db.notify(self.uids["b"], "Faol emas", "/")
        self.assertEqual(self.sent, [])
        db.ex("UPDATE users SET is_active=1 WHERE id=?", (self.uids["b"],))

    def test_10_admin_cannot_type_chat_id(self):
        _, html, _ = Client(USERS["admin"]).get(f"/users/{self.uids['b']}/edit")
        self.assertNotIn('name="telegram_chat_id"', html)
        self.assertIn("Taklif havolasi", html)
        db.ex("UPDATE users SET telegram_chat_id='777', tg_linked_at=NULL WHERE email=?", (USERS["member"],))
        db.init()
        self.assertEqual(db.q1("SELECT telegram_chat_id FROM users WHERE email=?", (USERS["member"],))["telegram_chat_id"], "")

    def test_11_morning_and_friday_messages(self):
        from datetime import datetime
        from app import rituals
        monday = datetime(2026, 11, 23, 8, 31)
        rituals.run_due(monday)
        rituals.run_due(monday)                                            # ikkinchi marta yuborilmaydi
        mine = [x for x in self.sent if x[0] == "7001" and not x[1].startswith("EDIT:")]
        self.assertEqual(len(mine), 1)
        text = mine[0][1]
        self.assertTrue(text.startswith("Xayrli tong, Sinov."))
        self.assertIn("Forobiy g'oyasi asosida, 186-bet", text)          # dushanba - 2-qator
        self.assertIn("Bugun: ", text)
        self.sent.clear()
        rituals.run_due(datetime(2026, 11, 23, 7, 0))                      # vaqti kelmagan
        self.assertEqual(self.sent, [])
        friday = datetime(2026, 11, 27, 18, 5)
        self.assertNotIn("Hafta ustasi", rituals.friday_text(rituals.week_of(friday.date())))   # tanlanmasa - blok yo'q
        db.ex("INSERT INTO recognitions(week, user_id, department, reason, picked_by, created_at) VALUES (?,?,?,?,?,?)",
              (rituals.week_of(friday.date()), self.uids["a"], "M Tech", "Mijoz loyihasini 2 kun oldin topshirdi", None, db.now()))
        rituals.run_due(friday)
        fr = [x[1] for x in self.sent if x[0] == "7001" and not x[1].startswith("EDIT:")]
        self.assertTrue(fr and fr[0].startswith("Hafta yakuni") and "Hafta ustasi: Sinov A · M Tech" in fr[0])

    def test_12_recognition_page(self):
        self.assertEqual(Client(USERS["member"]).get("/recognition")[0], 403)
        head = Client(USERS["head"])
        st, html, _ = head.get("/recognition")
        self.assertEqual(st, 200)
        from app import rituals
        if rituals.pick_open():
            st, _, loc = head.post("/recognition", {"user_id": self.uids["b"], "reason": "Hisobotni muddatidan oldin topshirdi"})
            self.assertEqual(st, 302)
            self.assertEqual(rituals.recognition()["user_id"], self.uids["b"])

    def test_13_token_not_in_audit_or_page(self):
        admin = Client(USERS["admin"])
        tok = "987654:" + "B" * 35
        admin.post("/admin/settings", {"s_telegram_bot_token": tok})
        self.assertEqual(db.setting("telegram_bot_token"), tok)
        self.assertNotIn(tok, admin.get("/admin/settings")[1])
        self.assertFalse(db.q1("SELECT 1 FROM audit_log WHERE before_json LIKE ? OR after_json LIKE ?", (f"%{tok}%", f"%{tok}%")))
        admin.post("/admin/settings", {"s_telegram_bot_token": ""})
        self.assertEqual(db.setting("telegram_bot_token"), tok)
        db.ex("UPDATE settings SET value=? WHERE key='telegram_bot_token'", ("123456:" + "A" * 35,))


class OnboardingTest(unittest.TestCase):
    def test_first_login_goes_through_three_steps(self):
        from app.web import hash_password
        email = "onb.new@mcompany.uz"
        uid = db.ex("""INSERT INTO users(full_name, email, role, hourly_cost, lang, is_active, password_hash, created_at)
                       VALUES (?,?,?,?,?,?,?,?)""", ("Yangi Xodim", email, "member", 0, "uz", 1, hash_password(seed.DEMO_PASSWORD), db.now()))
        c = Client(email, onboard=False)
        self.assertEqual(c.get("/")[2], "/onboarding")
        self.assertEqual(c.get("/tasks")[2], "/onboarding")
        self.assertEqual(c.get("/onboarding")[2], "/onboarding/1")
        self.assertEqual(c.get("/onboarding/3")[2], "/onboarding/1")               # qadam o'tkazib bo'lmaydi
        st, html, _ = c.get("/onboarding/1")
        self.assertIn("Haqiqiy baxtga erishish", html)
        self.assertIn("187-bet", html)
        st, html, _ = c.post("/onboarding/1", {"rules": "1"})                       # bittasi yetmaydi
        self.assertEqual(st, 200)
        self.assertEqual(c.post("/onboarding/1", {"rules": "1", "tgpass": "1"})[2], "/onboarding/2")
        u = db.q1("SELECT * FROM users WHERE id=?", (uid,))
        self.assertTrue(u["rules_accepted_at"] and u["rules_version"] == "2.0" and u["tg_password_confirmed_at"])
        self.assertIn("Yangi Xodim", c.get("/onboarding/2")[1])
        self.assertEqual(c.post("/onboarding/2", {})[2], "/onboarding/3")
        self.assertEqual(c.post("/onboarding/3", {})[2], "/")
        self.assertEqual(c.get("/")[0], 200)
        # qoidalar versiyasi o'zgarsa - faqat 1-qadam qayta so'raladi
        db.ex("UPDATE settings SET value='2.1' WHERE key='rules_version'")
        self.assertEqual(c.get("/")[2], "/onboarding")
        self.assertEqual(c.post("/onboarding/1", {"rules": "1", "tgpass": "1"})[2], "/")
        self.assertEqual(c.get("/")[0], 200)
        db.ex("UPDATE settings SET value='2.0' WHERE key='rules_version'")
        db.ex("UPDATE users SET is_active=0 WHERE id=?", (uid,))


class TaskArchiveDragTest(unittest.TestCase):
    """Rahbariyat (CEO) kartalarni sudray oladi; "Barcha vazifalar"da sudrab holat o'zgaradi; arxiv - qaytarish va o'chirish."""

    def _task(self, title, **kw):
        did_ = did("tech")
        return db.ex("""INSERT INTO tasks(title, description, department_id, creator_id, assignee_id, status, priority, created_at, updated_at)
                        VALUES (?,?,?,?,?,?,?,?,?)""", (title, "", did_, uid(USERS["head"]), uid(USERS["member"]),
                                                       kw.get("status", "todo"), "normal", db.now(), db.now()))

    def test_ceo_can_drag_and_manage_boards(self):
        ceo = Client(USERS["executive"])
        b = db.q1("SELECT id FROM boards ORDER BY id LIMIT 1")
        page = html.unescape(ceo.get(f"/boards/{b['id']}")[1])
        self.assertIn('draggable="true"', page)
        self.assertIn("data-open-dialog=\"addcol\"", page)                      # ustun qo'shish
        self.assertIn(">Arxivga<", page)
        self.assertIn(">O'chirish<", page)                                          # ikkala yo'l ham bor
        self.assertNotIn("Butunlay o'chirish", page)

    def test_all_tasks_drag_changes_status(self):
        tid = self._task("Sudraladigan vazifa")
        m = Client(USERS["member"])
        page = m.get("/tasks/all")[1]
        self.assertIn(f'data-task="{tid}" draggable="true"', page)
        self.assertIn("data-statusboard", page)
        st, _, _ = m.post(f"/tasks/{tid}/status", {"status": "in_progress"})
        self.assertEqual(st, 302)
        self.assertEqual(db.q1("SELECT status FROM tasks WHERE id=?", (tid,))["status"], "in_progress")
        self.assertEqual(m.post(f"/tasks/{tid}/status", {"status": "bad"})[0], 400)
        self.assertEqual(Client("nilufar@mcompany.uz").post(f"/tasks/{tid}/status", {"status": "done"})[0], 403)
        # loyiha (doska) kartasi: holatga mos ustunga o'tadi
        b = db.q1("SELECT * FROM boards ORDER BY id LIMIT 1")
        x = db.q1("SELECT * FROM tasks WHERE board_id=? AND status='todo' AND archived_at IS NULL LIMIT 1", (b["id"],))
        if x:
            ceo = Client(USERS["executive"])
            ceo.post(f"/tasks/{x['id']}/status", {"status": "review"})
            y = db.q1("SELECT t.status, c.type FROM tasks t JOIN board_columns c ON c.id=t.column_id WHERE t.id=?", (x["id"],))
            from app.views_boards import TYPE_STATUS
            self.assertEqual(y["status"], "review")
            self.assertEqual(TYPE_STATUS[y["type"]], "review")

    def test_archive_hides_everywhere_and_restores(self):
        tid = self._task("Arxiv sinovi")
        m = Client(USERS["member"])
        self.assertIn("Arxiv sinovi", m.get("/tasks/all")[1])
        self.assertEqual(Client("nilufar@mcompany.uz").post(f"/tasks/{tid}/archive", {"action": "archive"})[0], 403)
        h = Client(USERS["head"])
        st, _, loc = h.post(f"/tasks/{tid}/archive", {"action": "archive", "back": "/tasks/all"})
        self.assertEqual(loc, "/tasks/all?ok=task.archived_ok")
        self.assertNotIn("Arxiv sinovi", m.get("/tasks/all")[1])
        self.assertNotIn("Arxiv sinovi", m.get("/")[1])
        page = html.unescape(h.get("/tasks/archive")[1])
        self.assertIn("Arxiv sinovi", page)
        self.assertIn("Butunlay o'chirish", page)
        self.assertIn("Barcha vazifalar", page)                                     # loyihasiz vazifa - qayerdan
        self.assertIn("Bu vazifa arxivda", h.get(f"/tasks/{tid}")[1])
        self.assertEqual(h.post(f"/tasks/{tid}/status", {"status": "done"})[0], 404)   # arxivdagi vazifa ko'chmaydi
        h.post(f"/tasks/{tid}/archive", {"action": "restore", "back": "/tasks/archive"})
        self.assertIn("Arxiv sinovi", m.get("/tasks/all")[1])
        self.assertFalse(db.q1("SELECT archived_at FROM tasks WHERE id=?", (tid,))["archived_at"])


class CalendarTimeTest(unittest.TestCase):
    def test_weekly_labels_times_layers_and_deadlines(self):
        admin = Client(USERS["admin"])
        page = admin.get("/calendar/new")[1]
        self.assertNotIn("cal.rec.", page)                                      # kalit emas, matn chiqadi
        self.assertIn(">Har hafta<", page)
        self.assertIn('name="start_time"', page)
        d = db.today()
        st, _, loc = admin.post("/calendar/new", {"title": "Vaqtli uchrashuv", "kind_text": "Uchrashuv", "audience": "company",
                                                  "date": d, "recurrence": "weekly", "start_time": "14:00", "end_time": "16:00"})
        self.assertEqual(st, 302, loc)
        eid = int(re.search(r"/calendar/(\d+)", loc).group(1))
        e = db.q1("SELECT * FROM calendar_events WHERE id=?", (eid,))
        self.assertEqual((e["start_time"], e["end_time"], e["recurrence"]), ("14:00", "16:00", "weekly"))
        self.assertIn("14:00–16:00", admin.get(f"/calendar/{eid}")[1])
        self.assertIn("Har hafta", admin.get(f"/calendar?m={d[:7]}")[1])
        wk = admin.get(f"/calendar?view=week&day={d}")[1]                         # haftalik ko'rinish
        self.assertIn('class="wkgrid"', wk)
        self.assertIn("Vaqtli uchrashuv", wk)
        self.assertIn(">Hafta</a>", wk)
        self.assertEqual(admin.get("/calendar?view=week&day=bad")[0], 200)
        # noto'g'ri vaqt
        st, html, _ = admin.post("/calendar/new", {"title": "Xato vaqt", "kind_text": "Uchrashuv", "audience": "company",
                                                   "date": d, "start_time": "16:00", "end_time": "14:00"})
        self.assertEqual(st, 200)
        self.assertFalse(db.q1("SELECT 1 FROM calendar_events WHERE title='Xato vaqt'"))
        # bo'lim filtri: butun kompaniya tadbiri ham ko'rinadi
        tech = did("tech")
        self.assertIn("Vaqtli uchrashuv", Client(USERS["head"]).get(f"/calendar?m={d[:7]}&f=d:{tech}")[1])
        # vazifa muddati kalendarda, vazifaga havola bilan
        tid = db.ex("""INSERT INTO tasks(title, description, department_id, creator_id, assignee_id, status, priority, due_date, created_at, updated_at)
                       VALUES (?,?,?,?,?,?,?,?,?,?)""", ("Kalendardagi muddat", "", tech, uid(USERS["head"]), uid(USERS["member"]),
                                                        "todo", "normal", d, db.now(), db.now()))
        page = Client(USERS["member"]).get(f"/calendar?m={d[:7]}")[1]
        self.assertIn("Kalendardagi muddat", page)
        self.assertIn(f'href="/tasks/{tid}"', page)
        self.assertNotIn("Kalendardagi muddat", Client("nilufar@mcompany.uz").get(f"/calendar?m={d[:7]}")[1])   # ko'rmaydigan xodim


class CalendarRolesTest(unittest.TestCase):
    def tearDown(self):
        db.ex("DELETE FROM calendar_events WHERE title IN ('Lead uchrashuvi', 'Vaqtsiz kun', 'Vaqtli kun')")

    def test_lead_writes_past_locked_and_undated_tasks(self):
        tech = did("tech")
        d = db.today()
        past = (date.fromisoformat(d) - timedelta(days=3)).isoformat()
        # Lead (III rank, rol 'member') o'z bo'limiga yoza oladi
        lead_email = USERS["member"]
        db.ex("UPDATE users SET rank=3 WHERE email=?", (lead_email,))
        try:
            lead = Client(lead_email)
            self.assertEqual(lead.get("/calendar/new")[0], 200)
            st, _, loc = lead.post("/calendar/new", {"title": "Lead uchrashuvi", "kind_text": "Uchrashuv", "audience": "chosen",
                                                     "dept": str(tech), "date": d})
            self.assertEqual(st, 302, loc)
            st, _, _ = lead.post("/calendar/new", {"title": "Lead o'tgan kun", "kind_text": "Uchrashuv", "audience": "chosen",
                                                      "dept": str(tech), "date": past})
            self.assertEqual(st, 200)                                       # o'tgan kunga qo'ya olmaydi
            self.assertFalse(db.q1("SELECT 1 FROM calendar_events WHERE title=?", ("Lead o'tgan kun",)))
        finally:
            db.ex("UPDATE users SET rank=4 WHERE email=?", (lead_email,))
        self.assertEqual(Client(lead_email).get("/calendar/new")[0], 403)    # oddiy xodim yoza olmaydi
        # O'tib ketgan belgi: boshliq tega olmaydi, CEO va admin - ha
        st, _, loc = Client(USERS["admin"]).post("/calendar/new", {"title": "O'tgan yig'ilish", "kind_text": "Uchrashuv",
                                                                   "audience": "chosen", "dept": str(tech), "date": past})
        self.assertEqual(st, 302, loc)
        eid = int(re.search(r"/calendar/(\d+)", loc).group(1))
        db.ex("UPDATE calendar_events SET creator_id=? WHERE id=?", (uid(USERS["head"]), eid))   # hatto o'zi yaratgan bo'lsa ham
        head = Client(USERS["head"])
        self.assertEqual(head.get(f"/calendar/{eid}/edit")[0], 403)
        self.assertEqual(head.post(f"/calendar/{eid}/delete", {})[0], 403)
        self.assertIn("o'tib ketgan", html.unescape(head.get(f"/calendar/{eid}")[1]))
        self.assertEqual(Client("ceo@mcompany.uz").get(f"/calendar/{eid}/edit")[0], 200)
        self.assertEqual(Client("ceo@mcompany.uz").post(f"/calendar/{eid}/delete", {})[0], 302)
        self.assertFalse(db.q1("SELECT 1 FROM calendar_events WHERE id=?", (eid,)))
        # Muddatsiz vazifa qo'shilgan kunida kalendarda chiqadi
        tid = db.ex("""INSERT INTO tasks(title, description, department_id, creator_id, assignee_id, status, priority, due_date, created_at, updated_at)
                       VALUES (?,?,?,?,?,?,?,?,?,?)""", ("Muddatsiz vazifa", "", tech, uid(USERS["head"]), uid(USERS["member"]),
                                                        "todo", "normal", None, db.now(), db.now()))
        page = Client(USERS["member"]).get(f"/calendar?view=week&day={d}")[1]
        self.assertIn(f'href="/tasks/{tid}"', page)

    def test_board_deadline_and_optional_time(self):
        tech = did("tech")
        d = db.today()
        head = Client(USERS["head"])
        st, _, loc = head.post("/boards/new", {"goal": goal(), "name": "Kalendardagi loyiha", "description": "", "deadline": d, "dept": str(tech), "owner": str(uid(USERS["head"]))})
        self.assertEqual(st, 302, loc)
        bid = int(re.search(r"/boards/(\d+)", loc).group(1))
        page = Client(USERS["member"]).get(f"/calendar?m={d[:7]}")[1]
        self.assertIn("Kalendardagi loyiha", page)
        self.assertIn(f'href="/boards/{bid}"', page)
        self.assertNotIn("Kalendardagi loyiha", Client("nilufar@mcompany.uz").get(f"/calendar?m={d[:7]}")[1])
        # vaqt ixtiyoriy: belgi qo'yilmasa vaqt saqlanmaydi
        admin = Client(USERS["admin"])
        self.assertIn('name="has_time"', admin.get("/calendar/new")[1])
        st, _, loc = admin.post("/calendar/new", {"title": "Vaqtsiz kun", "kind_text": "Uchrashuv", "audience": "company", "date": d,
                                                  "time_mode": "1", "start_time": "14:00", "end_time": "16:00"})
        self.assertEqual(st, 302, loc)
        e = db.q1("SELECT * FROM calendar_events WHERE title='Vaqtsiz kun'")
        self.assertEqual((e["start_time"], e["end_time"]), ("", ""))
        st, _, loc = admin.post("/calendar/new", {"title": "Vaqtli kun", "kind_text": "Uchrashuv", "audience": "company", "date": d,
                                                  "time_mode": "1", "has_time": "1", "start_time": "14:00", "end_time": "16:00"})
        self.assertEqual(db.q1("SELECT start_time FROM calendar_events WHERE title='Vaqtli kun'")["start_time"], "14:00")

    def test_user_edit_form_not_nested(self):
        admin = Client(USERS["admin"])
        target = uid(USERS["member"])
        page = admin.get(f"/users/{target}/edit")[1]
        main = page[page.index('class="card form mform'):]
        main = main[:main.index("</form>")]
        self.assertNotIn("<form", main)                                    # ichma-ich forma yo'q
        self.assertIn('<button class="btn">', main)                        # "Saqlash" formaning ichida
        self.assertIn('form="tgf-invite"', main)


class FounderLedgerTest(unittest.TestCase):
    """Founder Time Ledger: spetsifikatsiyadagi qabul shartlari."""
    WEEK = "2020-01-06"          # o'tmishdagi toza hafta (takrorlanadigan belgilar bugundan boshlanadi)

    @classmethod
    def setUpClass(cls):
        from app import ledger
        cls.L = ledger
        cls.fid = uid("ceo@mcompany.uz")
        db.ex("INSERT INTO ledger_config(key, value) VALUES ('founder_user_id', ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (str(cls.fid),))
        cls.old = {k: db.setting(k) for k in ("device_approval", "telegram_bot_token", "work_start", "work_end")}
        db.ex("UPDATE settings SET value='09:00' WHERE key='work_start'")
        db.ex("UPDATE settings SET value='18:00' WHERE key='work_end'")

    @classmethod
    def tearDownClass(cls):
        for k, v in cls.old.items():
            db.ex("UPDATE settings SET value=? WHERE key=?", (v, k))
        db.ex("DELETE FROM calendar_events WHERE title LIKE 'LDG %'")
        db.ex("DELETE FROM ledger_touches")

    def ev(self, day, st, en, title, label=None, audience="private"):
        eid = db.ex("""INSERT INTO calendar_events(title, description, event_date, kind, creator_id, audience, recurrence, start_time, end_time,
                       created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                    (title, "", day, "meeting", self.fid, audience, "none", st, en, db.now(), db.now()))
        if label:
            self.L.set_label(eid, label)
        return eid

    def test_access_only_founder(self):
        url = f"/calendar?view=ledger&week={self.WEEK}"
        for email in ("admin@mcompany.uz", "jasur@mcompany.uz", "bekzod@mcompany.uz"):
            c = Client(email)
            self.assertEqual(c.get(url)[0], 404, email)
            self.assertEqual(c.get(f"/calendar/ledger?week={self.WEEK}")[0], 404, email)
            self.assertEqual(c.post("/calendar/ledger", {"action": "touch_add", "minutes": "5", "what": "x"})[0], 404, email)
            self.assertNotIn("view=ledger", c.get("/calendar")[1], email)               # menyuda ham yo'q
            self.assertNotIn("ledger", c.get("/permissions")[1], email)
        self.assertEqual(Client().get(f"/calendar/ledger?week={self.WEEK}")[0], 404)     # kirmagan ham 404 (login emas)
        # admin rolini olsa ham, rank I bo'lsa ham - faqat founder_user_id hal qiladi
        db.ex("UPDATE users SET role='executive', rank=1 WHERE email='jasur@mcompany.uz'")
        try:
            self.assertEqual(Client("jasur@mcompany.uz").get(url)[0], 404)
        finally:
            db.ex("UPDATE users SET role='head', rank=2 WHERE email='jasur@mcompany.uz'")
        self.assertFalse(db.q1("SELECT 1 FROM ledger_touches WHERE what='x'"))
        # asoschi: ochiladi, kalendarda tugma bor, auditga mazmunsiz yozuv
        ceo = Client("ceo@mcompany.uz")
        n0 = db.q1("SELECT COUNT(*) n FROM audit_log WHERE entity='Founder ledger viewed'")["n"]
        st, page, _ = ceo.get(url)
        self.assertEqual(st, 200)
        self.assertIn('href="/calendar?view=ledger"', ceo.get("/calendar")[1])
        self.assertIn('class="cal-bar"', page)                                          # kalendar ichida, Hafta/Oy/Yil kabi
        self.assertIn('class="on" href="/calendar?view=ledger"', page)
        self.assertEqual(ceo.get(f"/calendar/ledger?week={self.WEEK}")[0], 302)          # eski manzil - kalendarga
        a = db.q1("SELECT * FROM audit_log WHERE entity='Founder ledger viewed' ORDER BY id DESC LIMIT 1")
        self.assertEqual(db.q1("SELECT COUNT(*) n FROM audit_log WHERE entity='Founder ledger viewed'")["n"], n0 + 1)
        self.assertEqual((a["actor_id"], a["before_json"], a["after_json"]), (self.fid, None, None))

    def test_worked_example_and_display(self):
        W = date.fromisoformat(self.WEEK)
        d = [(W + timedelta(days=i)).isoformat() for i in range(7)]
        self.ev(d[0], "09:00", "18:00", "LDG kapital", "capital")
        self.ev(d[1], "09:00", "11:00", "LDG hire", "capital")
        self.ev(d[1], "11:00", "18:00", "LDG bottleneck", "bottleneck")
        self.ev(d[1], "18:00", "23:00", "LDG kechki delivery", "delivery")         # ish vaqtidan tashqari: +5 soat
        self.ev(d[2], "09:00", "11:00", "LDG bottleneck 2", "bottleneck")
        self.ev(d[2], "11:00", "16:00", "LDG investor", "relationships")
        self.ev(d[2], "16:00", "18:00", "LDG Kengash yig'ilishi")                     # avtomatik qoida: Review
        self.ev(d[3], "09:00", "10:00", "LDG review", "review")
        self.ev(d[3], "10:00", "18:00", "LDG mijoz ishi", "delivery")
        self.ev(d[3], "12:00", "13:00", "LDG ustma-ust", "capital")                   # keyin boshlangan - hisobga kirmaydi
        self.ev(d[4], "09:00", "13:00", "LDG mijoz 2", "delivery")
        self.L.add_touch(self.fid, 30, "LDG touch", f"{d[4]} 10:30")                    # ustma-ust touch
        self.ev(d[5], "", "", "LDG butun kun")                                        # vaqtsiz - hisobga kirmaydi
        c = self.L.compute(db.q1("SELECT * FROM users WHERE id=?", (self.fid,)), W)
        hours = {k: c["minutes"][k] / 60 for k in self.L.BUCKETS}
        self.assertEqual(hours, {"capital": 11, "bottleneck": 9, "relationships": 5, "review": 3, "delivery": 17, "unaccounted": 5})
        self.assertEqual(c["total"], 50 * 60)
        self.assertEqual(c["pct_round"], {"capital": 22, "bottleneck": 18, "relationships": 10, "review": 6, "delivery": 34, "unaccounted": 10})
        self.assertEqual(sum(c["pct_round"].values()), 100)
        page = html.unescape(Client("ceo@mcompany.uz").get(f"/calendar?view=ledger&week={self.WEEK}")[1])
        self.assertIn("22% · reja 40%", page)
        self.assertIn('style="width:22.00%"', page)                                    # to'ldirish = haqiqiy %
        self.assertIn('class="lb-plan" style="left:40%"', page)                         # reja belgisi
        self.assertIn('class="ltile red"', page)                                        # Delivery > 0
        self.assertNotIn("hisob ishonchsiz", page)                                      # hisobsiz 10% < 20%
        self.assertIn("Qoidaga aylantirish", page)
        self.assertIn("/tasks/new?title=", page)
        # bo'sh hafta: hamma hisobsiz - ogohlantirish
        page = html.unescape(Client("ceo@mcompany.uz").get("/calendar?view=ledger&week=2019-06-03")[1])
        en = Client("ceo@mcompany.uz")
        db.ex("UPDATE users SET lang='en' WHERE id=?", (self.fid,))
        try:
            pe = html.unescape(en.get(f"/calendar?view=ledger&week={self.WEEK}")[1])
            self.assertIn("22% · plan 40% · 11 h", pe)                                   # tarjima: soat -> h
            self.assertNotIn(" soat", pe)
        finally:
            db.ex("UPDATE users SET lang='uz' WHERE id=?", (self.fid,))
        self.assertIn("hisob ishonchsiz", page)
        # har qanday hafta uchun 100%
        for wk in ("2019-06-03", self.WEEK, db.today()):
            c = self.L.compute(db.q1("SELECT * FROM users WHERE id=?", (self.fid,)), wk)
            if c["total"]:                                                             # dushanba tongida joriy hafta hali bo'sh
                self.assertEqual(sum(c["pct_round"].values()), 100)

    def test_touch_from_telegram_and_busy(self):
        from app import telegram
        sent = []
        orig = (telegram._api, telegram._send_async)
        telegram._api = lambda m, p=None, timeout=10: sent.append(p) or {"message_id": 1}
        telegram._send_async = lambda chat, text, markup=None: sent.append(text)
        try:
            db.ex("UPDATE users SET telegram_chat_id='81001', tg_linked_at=? WHERE id=?", (db.now(), self.fid))
            db.ex("UPDATE users SET telegram_chat_id='81002', tg_linked_at=? WHERE email='bekzod@mcompany.uz'", (db.now(),))
            msg = lambda chat, text: {"message": {"chat": {"id": chat, "type": "private"}, "from": {"id": chat, "is_bot": False},
                                                  "text": text, "date": int(time.time())}}
            r = telegram.handle_update(msg(81002, "/touch 30 test"))
            self.assertEqual(r, telegram._help())                                       # buyruq yo'qdek
            self.assertFalse(db.q1("SELECT 1 FROM ledger_touches WHERE what='test'"))
            db.ex("DELETE FROM calendar_events WHERE event_date=?", (db.today(),))          # boshqa testlarning tadbirlari vaqtga to'qnashmasin
            before = self.L.compute(db.q1("SELECT * FROM users WHERE id=?", (self.fid,)), db.today())["minutes"]["delivery"]
            r = telegram.handle_update(msg(81001, "/touch 30 test"))
            self.assertIn("Yozildi", r)
            self.assertTrue(db.q1("SELECT 1 FROM ledger_touches WHERE what='test' AND minutes=30 AND user_id=?", (self.fid,)))
            after = self.L.compute(db.q1("SELECT * FROM users WHERE id=?", (self.fid,)), db.today())["minutes"]["delivery"]
            self.assertGreaterEqual(after - before, 1)
            self.assertIn("Format", telegram.handle_update(msg(81001, "/touch abc")))
        finally:
            telegram._api, telegram._send_async = orig
            db.ex("UPDATE users SET telegram_chat_id='', tg_linked_at=NULL WHERE id=? OR email='bekzod@mcompany.uz'", (self.fid,))
        # touch: shu hafta tahrirlanadi va o'chiriladi
        ceo = Client("ceo@mcompany.uz")
        x = db.q1("SELECT * FROM ledger_touches WHERE what='test'")
        self.assertEqual(ceo.post("/calendar/ledger", {"action": "touch_edit", "touch": str(x["id"]), "minutes": "45", "what": "test2"})[0], 302)
        self.assertEqual(db.q1("SELECT minutes FROM ledger_touches WHERE id=?", (x["id"],))["minutes"], 45)
        self.assertEqual(ceo.post("/calendar/ledger", {"action": "touch_delete", "touch": str(x["id"])})[0], 302)
        self.assertFalse(db.q1("SELECT 1 FROM ledger_touches WHERE id=?", (x["id"],)))
        # asoschining shaxsiy tadbiri boshqalarga "Band"
        self.ev(db.today(), "15:00", "16:00", "LDG maxfiy uchrashuv")
        wk = Client("bekzod@mcompany.uz").get(f"/calendar?view=week&day={db.today()}")[1]
        self.assertNotIn("LDG maxfiy uchrashuv", wk)
        self.assertIn("Band", wk)
        self.assertIn("LDG maxfiy uchrashuv", ceo.get(f"/calendar?view=week&day={db.today()}")[1])


class DeviceKickTest(unittest.TestCase):
    def test_kick_only_own_device(self):
        old = db.setting("device_approval"), db.setting("telegram_bot_token")
        db.ex("UPDATE settings SET value='off' WHERE key='device_approval'")
        db.ex("UPDATE settings SET value=? WHERE key='telegram_bot_token'", ("123456:" + "A" * 35,))
        try:
            me = Client("madina@mcompany.uz")
            other = Client("madina@mcompany.uz")                                  # ikkinchi brauzer
            mid = uid("madina@mcompany.uz")
            db.ex("UPDATE users SET telegram_chat_id='82001', tg_linked_at=? WHERE id=?", (db.now(), mid))
            db.ex("UPDATE devices SET approved_at=?, trusted_until=? WHERE user_id=?", (db.now(), time.time() + 3600, mid))
            devs = db.q("SELECT id FROM devices WHERE user_id=? ORDER BY id", (mid,))
            self.assertGreaterEqual(len(devs), 2)
            page = me.get("/me")[1]
            self.assertIn('value="kick"', page)
            # boshqa xodimning qurilmasi - 404
            foreign = db.q1("SELECT id FROM devices WHERE user_id!=? LIMIT 1", (mid,))
            if foreign:
                self.assertEqual(me.post("/me/telegram", {"action": "kick", "device": str(foreign["id"])})[0], 404)
                self.assertFalse(db.q1("SELECT revoked_at FROM devices WHERE id=?", (foreign["id"],))["revoked_at"])
            # ikkinchi brauzerni chiqarish
            other_dev = db.q1("SELECT device_id FROM sessions WHERE token=?", (other.cookies["mos_session"],))["device_id"]
            st, _, loc = me.post("/me/telegram", {"action": "kick", "device": str(other_dev)})
            self.assertEqual((st, loc.split("?")[0]), (302, "/me"))
            self.assertTrue(db.q1("SELECT revoked_at FROM devices WHERE id=?", (other_dev,))["revoked_at"])
            self.assertEqual(other.get("/")[0], 302)                                     # u yerda sessiya yopildi
            self.assertEqual(me.get("/")[0], 200)                                        # menda - ochiq
        finally:
            db.ex("UPDATE settings SET value=? WHERE key='device_approval'", (old[0],))
            db.ex("UPDATE settings SET value=? WHERE key='telegram_bot_token'", (old[1],))
            db.ex("UPDATE users SET telegram_chat_id='', tg_linked_at=NULL WHERE email='madina@mcompany.uz'")


class TaskFlowTest(unittest.TestCase):
    """Tasks 2.14: ijrochi faqat o'zinikini suradi, tasdiqlash - tekshiruvchi; vaqt va soat hisobi; o'chirish qoidasi."""

    def _board(self, name):
        st, _, loc = Client(USERS["head"]).post("/boards/new", {"goal": goal(), "name": name, "dept": did("tech"), "color": "#0061fe",
                                                               "owner": str(uid(USERS["head"]))})
        self.assertEqual(st, 302)
        return int(re.search(r"/boards/(\d+)", loc).group(1))

    def _col(self, bid, typ):
        return db.q1("SELECT id FROM board_columns WHERE board_id=? AND type=? ORDER BY position", (bid, typ))["id"]

    def _card_for_member(self, bid, title):
        h = Client(USERS["head"])
        h.post(f"/boards/{bid}/cards", {"column": self._col(bid, "assigned"), "title": title, "assignee": str(uid(USERS["member"]))})
        x = db.q1("SELECT * FROM tasks WHERE title=?", (title,))
        if x["assignee_id"] != uid(USERS["member"]):
            db.ex("UPDATE tasks SET assignee_id=? WHERE id=?", (uid(USERS["member"]), x["id"]))
        return x["id"]

    def _move(self, c, tid, col, **kw):
        c.extra = {"HTTP_X_REQUESTED_WITH": "fetch"}
        try:
            return c.post(f"/tasks/{tid}/move", {"column": col, **kw})
        finally:
            c.extra = {}

    def test_assignee_moves_own_reviewer_approves(self):
        bid = self._board("Oqim doskasi")
        tid = self._card_for_member(bid, "Oqim kartasi")
        m, h = Client(USERS["member"]), Client(USERS["head"])
        self.assertEqual(self._move(m, tid, self._col(bid, "acknowledged"))[0], 204)          # qabul qildim
        self.assertTrue(db.q1("SELECT accepted_at FROM tasks WHERE id=?", (tid,))["accepted_at"])
        self.assertEqual(self._move(m, tid, self._col(bid, "in_progress"))[0], 204)           # qilyapman
        st, body, _ = self._move(m, tid, self._col(bid, "approved"))                           # o'zi tasdiqlay olmaydi
        self.assertEqual(st, 403)
        self.assertIn("tekshiruvchi", html.unescape(body))
        st, body, _ = self._move(m, tid, self._col(bid, "completed"))                          # soatsiz - so'raladi
        self.assertEqual(st, 409)
        self.assertIn('"need": "hours"', body)
        self.assertEqual(self._move(m, tid, self._col(bid, "completed"), hours="2.5")[0], 204)
        x = db.q1("SELECT * FROM tasks WHERE id=?", (tid,))
        self.assertEqual((x["status"], x["spent_hours"]), ("review", 2.5))
        self.assertTrue(x["completed_at"])
        self.assertTrue(db.q1("SELECT 1 FROM timelogs WHERE task_id=? AND hours=2.5", (tid,)))
        # begona xodim (Media) - umuman sura olmaydi
        self.assertEqual(Client("madina@mcompany.uz").post(f"/tasks/{tid}/move", {"column": self._col(bid, "approved")})[0], 403)
        # tekshiruvchi: sababsiz qaytara olmaydi, sabab bilan qaytaradi, keyin tasdiqlaydi
        st, body, _ = self._move(h, tid, self._col(bid, "return_fixes"))
        self.assertEqual((st, '"need": "reason"' in body), (409, True))
        self.assertEqual(self._move(h, tid, self._col(bid, "return_fixes"), reason="Logotip rangini tuzating")[0], 204)
        self.assertEqual(self._move(m, tid, self._col(bid, "completed"), hours="1")[0], 204)
        self.assertEqual(self._move(h, tid, self._col(bid, "approved"))[0], 204)
        x = db.q1("SELECT * FROM tasks WHERE id=?", (tid,))
        self.assertEqual((x["status"], x["spent_hours"]), ("done", 3.5))
        self.assertTrue(x["approved_at"])
        kinds = [r["kind"] for r in db.q("SELECT kind FROM task_notes WHERE task_id=? ORDER BY id", (tid,))]
        self.assertEqual(kinds, ["accepted", "submitted", "return_fixes", "submitted", "approved"])
        page = html.unescape(m.get(f"/tasks/{tid}")[1])
        self.assertIn("Qabul qilib bajardi", page)
        self.assertIn("Logotip rangini tuzating", page)
        # ijrochiga tasdiqlash tugmasi ko'rinmaydi
        db.ex("UPDATE tasks SET status='review', column_id=? WHERE id=?", (self._col(bid, "completed"), tid))
        self.assertNotIn(">✔ Tasdiqlash<", html.unescape(m.get(f"/tasks/{tid}")[1]))
        self.assertIn("✔ Tasdiqlash", html.unescape(h.get(f"/tasks/{tid}")[1]))

    def test_in_progress_limit(self):
        bid = self._board("Limit doskasi")
        ids = [self._card_for_member(bid, f"Limit {i}") for i in range(4)]
        m = Client(USERS["member"])
        db.ex("UPDATE tasks SET status='review' WHERE assignee_id=? AND status='in_progress' AND title NOT LIKE 'Limit %'",
              (uid(USERS["member"]),))
        for tid in ids[:3]:
            self.assertEqual(self._move(m, tid, self._col(bid, "in_progress"))[0], 204)
        st, body, _ = self._move(m, ids[3], self._col(bid, "in_progress"))
        self.assertEqual(st, 409)
        self.assertIn("3", body)

    def test_delete_rules(self):
        bid = self._board("O'chirish doskasi")
        h, a = Client(USERS["head"]), Client(USERS["admin"])
        h.post(f"/boards/{bid}/cards", {"column": self._col(bid, "assigned"), "title": "Yangi karta"})
        tid = db.q1("SELECT id FROM tasks WHERE title='Yangi karta'")["id"]
        db.ex("UPDATE tasks SET created_at='2020-01-01 10:00:00' WHERE id=?", (tid,))       # 10 daqiqadan eski
        self.assertEqual(h.post(f"/tasks/{tid}/delete", {})[0], 403)                          # endi faqat arxiv
        self.assertEqual(Client(USERS["executive"]).post(f"/tasks/{tid}/delete", {})[0], 403)
        st, _, loc = a.post(f"/tasks/{tid}/delete", {})                                        # admin - sababsiz yo'q
        self.assertIn("err=flow.err_delete_reason", loc)
        self.assertTrue(db.q1("SELECT 1 FROM tasks WHERE id=?", (tid,)))
        self.assertEqual(a.post(f"/tasks/{tid}/delete", {"reason": "Test uchun yaratilgan edi"})[0], 302)
        self.assertFalse(db.q1("SELECT 1 FROM tasks WHERE id=?", (tid,)))
        a_log = db.q1("SELECT after_json FROM audit_log WHERE entity='Task' AND entity_id=? ORDER BY id DESC LIMIT 1", (tid,))
        self.assertIn("Test uchun", a_log["after_json"])

    def test_board_owner(self):
        h = Client(USERS["head"])
        st, page, _ = h.post("/boards/new", {"goal": goal(), "name": "Egasiz loyiha", "dept": did("tech")})
        self.assertEqual(st, 200)                                                               # ega majburiy
        self.assertIn("Loyiha egasini", html.unescape(page))
        st, _, loc = h.post("/boards/new", {"goal": goal(), "name": "Egali loyiha", "dept": did("tech"), "owner": str(uid(USERS["member"]))})
        self.assertEqual(st, 302)
        b = db.q1("SELECT * FROM boards WHERE name='Egali loyiha'")
        self.assertEqual(b["owner_id"], uid(USERS["member"]))
        self.assertIn("Bekzod", h.get(f"/boards/{b['id']}")[1])
        # asoschi uchun ega ixtiyoriy - o'zi bo'ladi
        old = db.setting("founder_email", "")
        db.ex("UPDATE settings SET value='ceo@mcompany.uz' WHERE key='founder_email'")
        try:
            st, _, loc = Client(USERS["executive"]).post("/boards/new", {"goal": goal(), "name": "Asoschi loyihasi", "dept": did("tech")})
            self.assertEqual(st, 302)
            self.assertEqual(db.q1("SELECT owner_id FROM boards WHERE name='Asoschi loyihasi'")["owner_id"], uid(USERS["executive"]))
        finally:
            db.ex("UPDATE settings SET value=? WHERE key='founder_email'", (old,))


class RequestFlow214Test(unittest.TestCase):
    def test_assign_creates_task_and_task_approval_closes_request(self):
        m, h = Client(USERS["member"]), Client("madina@mcompany.uz")
        page = html.unescape(Client("madina@mcompany.uz").get("/requests/new")[1])
        self.assertIn('name="done_when"', page)
        self.assertNotIn('name="priority"', page)
        m.post("/requests/new", {"from": str(did("tech")), "to": str(did("media")), "title": "RF video kerak ertaga",
                                 "need": "Mijoz uchun 30 soniyalik video kerak", "done_when": "Video yuklansa", "due": RQ_DUE()})
        r = db.q1("SELECT * FROM requests WHERE title='RF video kerak ertaga'")
        head = db.q1("""SELECT u.email FROM memberships ms JOIN users u ON u.id=ms.user_id
                        WHERE ms.department_id=? AND ms.is_head=1""", (did("media"),))["email"]
        mad = uid("madina@mcompany.uz")
        Client(head).post(f"/requests/{r['id']}/action", {"action": "assign", "assignee": str(mad)})
        x = db.q1("SELECT * FROM tasks WHERE request_id=?", (r["id"],))
        self.assertEqual((x["assignee_id"], x["reviewer_id"]), (mad, uid(USERS["member"])))
        h.post(f"/tasks/{x['id']}", {"status": "in_progress"})
        h.post(f"/tasks/{x['id']}", {"status": "review", "hours": "1.5"})
        self.assertEqual(db.q1("SELECT status FROM requests WHERE id=?", (r["id"],))["status"], "done")
        m.post(f"/tasks/{x['id']}", {"status": "done"})
        self.assertEqual(db.q1("SELECT status FROM requests WHERE id=?", (r["id"],))["status"], "closed")


class DeptCardsTest(unittest.TestCase):
    def test_order_about_founder_and_full_card(self):
        html_ = Client(USERS["member"]).get("/messenger")[1]
        names = re.findall(r'<article class="ccard".*?<h3>(.*?)</h3>', html_, re.S)
        want = ["M Finance", "M Sales", "M Tech", "M Media", "M Marketing", "M Operations", "M Culture",
                "M Shield", "M Venture", "Falco"]
        self.assertEqual([n for n in names if n in want + ["Council"]], want)                # Council - faqat asoschi va rank I
        ex = Client(USERS["executive"]).get("/messenger")[1]
        self.assertEqual(re.findall(r'<article class="ccard".*?<h3>(.*?)</h3>', ex, re.S)[0], "Council")
        office = db.q1("SELECT id FROM departments WHERE code='office'")["id"]
        self.assertEqual(Client(USERS["member"]).get(f"/messenger/dept/{office}")[0], 404)
        self.assertIn("Asoschiga yozish", html.unescape(html_))                      # 2.38: asoschi kartasida "Asoschi eshigi ochiq"
        self.assertIn('class="chero-side"', html_)
        self.assertNotIn("<h3>HR</h3>", html_) if not db.q1("""SELECT 1 FROM memberships m JOIN departments d ON d.id=m.department_id
                                                               JOIN users u ON u.id=m.user_id WHERE d.code='hr' AND u.is_active=1""") else None
        t_ = html.unescape(html_)
        self.assertIn("Shunchaki ish joyi emas. Tizim.", t_)
        self.assertIn("Madinai Fozila", t_)
        self.assertLess(t_.index("Biz haqimizda"), t_.index("Nega M'ni qurdim"))           # asoschi - kompaniyadan keyin
        self.assertLess(t_.index("Nega M'ni qurdim"), t_.index('class="seg mseg"'))       # tablardan oldin
        tech = db.q1("SELECT id FROM departments WHERE code='tech'")["id"]
        page = html.unescape(Client(USERS["member"]).get(f"/messenger/dept/{tech}")[1])
        self.assertIn("Me'mor", page)
        self.assertIn("A'zolarning mas'uliyati", page)
        self.assertEqual(db.q1("SELECT COUNT(*) n FROM migrations WHERE key='dept_cards_v1'")["n"], 1)


class FounderAdminOrgTest(unittest.TestCase):
    def test_founder_with_admin_role_edits_seats(self):
        from app import perms_v2
        admin = db.q1("SELECT * FROM users WHERE email=?", (USERS["admin"],))
        self.assertFalse(perms_v2.can_edit_org(admin))                     # oddiy admin - texnik, o'rinlarni o'zgartirmaydi
        old = db.setting("founder_email", "")
        db.ex("UPDATE settings SET value=? WHERE key='founder_email'", (USERS["admin"],))
        try:
            admin = db.q1("SELECT * FROM users WHERE email=?", (USERS["admin"],))
            self.assertEqual(perms_v2.rank(admin), 1)                     # asoschi (roli admin bo'lsa ham) - rank I
            self.assertTrue(perms_v2.can_edit_org(admin))
            sid = db.q1("SELECT id FROM seats LIMIT 1")["id"]
            self.assertNotIn(" disabled", Client(USERS["admin"]).get(f"/org/seats/{sid}")[1].split('name="name"')[1][:200])
        finally:
            db.ex("UPDATE settings SET value=? WHERE key='founder_email'", (old,))
        self.assertIn(" disabled", Client(USERS["member"]).get(f"/org/seats/{sid}")[1].split('name="name"')[1][:200])


class Tasks218Test(unittest.TestCase):
    """2.18: Bottleneck sikli, maqsad, Done means, Blocked, eskalatsiya, ishonchlilik, loyiha salomatligi."""

    def test_bottleneck_cycle(self):
        ex, m, a = Client(USERS["executive"]), Client(USERS["member"]), Client(USERS["admin"])
        self.assertEqual(m.get("/bottlenecks")[0], 200)                                   # ko'radi
        self.assertEqual(m.get("/bottlenecks/new")[0], 403)                               # yaratolmaydi
        self.assertEqual(a.get("/bottlenecks/new")[0], 403)                               # admin - texnik
        st, _, _ = ex.post("/bottlenecks/new", {"title": "Lidlar sifati past", "description": "Konversiya 2%", "owner": str(uid(USERS["head"]))})
        self.assertEqual(st, 302)
        bn = db.q1("SELECT * FROM bottlenecks WHERE title='Lidlar sifati past'")
        self.assertEqual(bn["status"], "open")
        # vazifa unga bog'lanadi va sahifada hisob ko'rinadi
        st, _, _ = m.post("/tasks/new", {"goal": f"bn:{bn['id']}", "title": "BN vazifa", "department": did("tech"),
                                          "assignee": str(uid(USERS["member"])), "status": "todo", "priority": "normal"})
        self.assertEqual(st, 302)
        x = db.q1("SELECT * FROM tasks WHERE title='BN vazifa'")
        self.assertEqual(x["bottleneck_id"], bn["id"])
        db.ex("INSERT INTO timelogs(user_id, department_id, task_id, work_date, hours, note, cost, created_at) VALUES (?,?,?,?,?,?,?,?)",
              (uid(USERS["member"]), did("tech"), x["id"], db.today(), 3, "t", 150000, db.now()))
        page = html.unescape(m.get("/bottlenecks")[1])
        self.assertIn("Lidlar sifati past", page)
        self.assertIn(">3<", page.replace(" ", ""))
        self.assertIn("BN vazifa", m.get(f"/tasks/all?bn={bn['id']}")[1])
        # hal qilish - sababsiz yo'q
        st, _, loc = ex.post(f"/bottlenecks/{bn['id']}/status", {"status": "resolved"})
        self.assertIn("err=bn.err_resolution", loc)
        ex.post(f"/bottlenecks/{bn['id']}/status", {"status": "resolved", "resolution": "Yangi saralash skripti joriy qilindi"})
        self.assertEqual(db.q1("SELECT status FROM bottlenecks WHERE id=?", (bn["id"],))["status"], "resolved")
        self.assertEqual(m.post(f"/bottlenecks/{bn['id']}/status", {"status": "open"})[0], 403)

    def test_goal_required_done_means_and_board_inherit(self):
        m, h = Client(USERS["member"]), Client(USERS["head"])
        st, page, _ = m.post("/tasks/new", {"title": "Maqsadsiz", "department": did("tech"), "status": "todo", "priority": "normal"})
        self.assertEqual(st, 200)
        self.assertIn("Maqsadni tanlang", html.unescape(page))
        st, page, _ = h.post("/tasks/new", {"goal": goal(), "title": "Topshiriq bekzodga", "department": did("tech"),
                                             "assignee": str(uid(USERS["member"])), "status": "todo", "priority": "normal", "due": future(2)})
        self.assertIn("Bajarildi degani", html.unescape(page))                              # done means yo'q
        st, _, _ = h.post("/tasks/new", {"goal": goal(), "title": "Topshiriq bekzodga", "department": did("tech"), "status": "todo",
                                          "assignee": str(uid(USERS["member"])), "priority": "normal", "due": future(2),
                                          "done_means": "Hisobot jadvalda, raqamlar tekshirilgan"})
        self.assertEqual(st, 302)
        x = db.q1("SELECT * FROM tasks WHERE title='Topshiriq bekzodga'")
        self.assertEqual(x["done_means"], "Hisobot jadvalda, raqamlar tekshirilgan")
        self.assertIn("Hisobot jadvalda", html.unescape(m.get(f"/tasks/{x['id']}")[1]))
        # loyiha: maqsad majburiy, karta maqsadni loyihadan oladi
        st, page, _ = h.post("/boards/new", {"name": "Maqsadsiz loyiha", "dept": did("tech"), "owner": str(uid(USERS["head"]))})
        self.assertEqual(st, 200)
        st, _, loc = h.post("/boards/new", {"name": "Maqsadli loyiha", "dept": did("tech"), "owner": str(uid(USERS["head"])),
                                            "goal": goal(), "hours_budget": "10"})
        self.assertEqual(st, 302)
        b = db.q1("SELECT * FROM boards WHERE name='Maqsadli loyiha'")
        self.assertEqual(b["hours_budget"], 10)
        col = db.q1("SELECT id FROM board_columns WHERE board_id=? ORDER BY position LIMIT 1", (b["id"],))["id"]
        h.post(f"/boards/{b['id']}/cards", {"column": col, "title": "Loyiha kartasi"})
        card = db.q1("SELECT * FROM tasks WHERE title='Loyiha kartasi'")
        self.assertEqual(card["seat_id"], b["seat_id"])
        bp = html.unescape(h.get(f"/boards/{b['id']}")[1])
        self.assertIn("Rejada", bp)                                                         # salomatlik
        # muddati o'tgan 3 ta vazifa -> Kechikmoqda
        for i in range(3):
            db.ex("""INSERT INTO tasks(title, department_id, creator_id, status, priority, due_date, board_id, column_id, created_at, updated_at)
                     VALUES (?,?,?,?,?,?,?,?,?,?)""", (f"Kech {i}", did("tech"), uid(USERS["head"]), "todo", "normal", "2020-01-01",
                                                       b["id"], col, db.now(), db.now()))
        self.assertIn("Kechikmoqda", html.unescape(h.get(f"/boards/{b['id']}")[1]))

    def test_blocked_and_daily_report(self):
        from datetime import datetime
        from app import reminders
        m = Client(USERS["member"])
        m.post("/tasks/new", {"goal": goal(), "title": "Bloklanadigan", "department": did("tech"),
                              "assignee": str(uid(USERS["member"])), "status": "todo", "priority": "normal"})
        x = db.q1("SELECT * FROM tasks WHERE title='Bloklanadigan'")
        st, _, loc = m.post(f"/tasks/{x['id']}/block", {"action": "block", "reason": "x"})
        self.assertIn("err=block.err", loc)
        m.post(f"/tasks/{x['id']}/block", {"action": "block", "reason": "Serverga kirish yo'q", "by": "Hosting provayderi"})
        x = db.q1("SELECT * FROM tasks WHERE id=?", (x["id"],))
        self.assertTrue(x["blocked_at"])
        self.assertEqual(Client("madina@mcompany.uz").post(f"/tasks/{x['id']}/block", {"action": "unblock"})[0], 403)
        db.ex("UPDATE tasks SET blocked_at='2020-01-01 10:00:00' WHERE id=?", (x["id"],))
        db.ex("DELETE FROM job_runs WHERE key LIKE 'blocked_report:%'")
        coo = uid(USERS["executive"])
        n0 = db.q1("SELECT COUNT(*) n FROM notifications WHERE user_id=?", (coo,))["n"]
        at = datetime.combine(datetime.fromisoformat(db.today()), datetime.min.time()).replace(hour=10)
        self.assertGreaterEqual(reminders.run_blocked_report(at), 1)
        self.assertGreater(db.q1("SELECT COUNT(*) n FROM notifications WHERE user_id=?", (coo,))["n"], n0)
        self.assertEqual(reminders.run_blocked_report(at), 0)                               # kuniga bir marta
        m.post(f"/tasks/{x['id']}/block", {"action": "unblock"})
        self.assertIsNone(db.q1("SELECT blocked_at FROM tasks WHERE id=?", (x["id"],))["blocked_at"])

    def test_escalation_ladder_and_reliability(self):
        from datetime import datetime, timedelta, date as ddate
        from app import reminders, taskflow
        today = ddate.fromisoformat(db.today())
        tid = db.ex("""INSERT INTO tasks(title, department_id, assignee_id, creator_id, status, priority, due_date, created_at, updated_at)
                       VALUES (?,?,?,?,?,?,?,?,?)""", ("Eskalatsiya", did("tech"), uid(USERS["member"]), uid(USERS["head"]), "todo",
                                                       "normal", (today - timedelta(days=1)).isoformat(), db.now(), db.now()))
        now = datetime.combine(today, datetime.min.time()).replace(hour=10)
        reminders.run_escalation(now)
        self.assertEqual(db.q1("SELECT escalation FROM tasks WHERE id=?", (tid,))["escalation"], 1)
        db.ex("UPDATE tasks SET due_date=? WHERE id=?", ((today - timedelta(days=5)).isoformat(), tid))
        coo = uid(USERS["executive"])
        n0 = db.q1("SELECT COUNT(*) n FROM notifications WHERE user_id=? AND link=?", (coo, f"/tasks/{tid}"))["n"]
        reminders.run_escalation(now)
        self.assertEqual(db.q1("SELECT escalation FROM tasks WHERE id=?", (tid,))["escalation"], 3)
        self.assertEqual(db.q1("SELECT COUNT(*) n FROM notifications WHERE user_id=? AND link=?", (coo, f"/tasks/{tid}"))["n"], n0 + 1)
        reminders.run_escalation(now)                                                       # takrorlanmaydi
        self.assertEqual(db.q1("SELECT COUNT(*) n FROM notifications WHERE user_id=? AND link=?", (coo, f"/tasks/{tid}"))["n"], n0 + 1)
        # ishonchlilik: 2 ta vaqtida, 1 ta kech -> 67%
        u = db.ex("INSERT INTO users(full_name, email, role, password_hash, created_at) VALUES (?,?,?,?,?)",
                  ("Ishonch Test", "rel@mcompany.uz", "member", "x", db.now()))
        d = today.isoformat()
        for i, comp in enumerate((d, d, (today + timedelta(days=2)).isoformat())):
            db.ex("""INSERT INTO tasks(title, department_id, assignee_id, creator_id, status, priority, due_date, completed_at, created_at, updated_at)
                     VALUES (?,?,?,?,?,?,?,?,?,?)""", (f"R{i}", did("tech"), u, u, "done", "normal", d, comp + " 12:00:00", db.now(), db.now()))
        self.assertEqual(taskflow.reliability(u)[:3], (67, 3, 2))
        self.assertIn("Ishonchlilik", html.unescape(Client(USERS["admin"]).get(f"/users/{u}")[1]))


class Tasks218bTest(unittest.TestCase):
    """Checklist, vazifa/mijoz xarajati va marja, tashlash - faqat boshliq."""

    def test_checklist_cost_margin_and_drop(self):
        m, h = Client(USERS["member"]), Client(USERS["head"])
        h.post("/tasks/new", {"goal": goal(), "title": "Checklist vazifa", "department": did("tech"), "status": "todo", "priority": "normal",
                              "assignee": str(uid(USERS["member"])), "due": future(2), "done_means": "Uchala qadam bajarilgan"})
        x = db.q1("SELECT * FROM tasks WHERE title='Checklist vazifa'")
        for b in ("Dizayn", "Kod", "Test"):
            m.post(f"/tasks/{x['id']}/checklist", {"action": "add", "body": b})
        items = db.q("SELECT * FROM task_checklist WHERE task_id=? ORDER BY position", (x["id"],))
        self.assertEqual([i["body"] for i in items], ["Dizayn", "Kod", "Test"])
        m.post(f"/tasks/{x['id']}/checklist", {"action": "toggle", "item": str(items[0]["id"])})
        self.assertEqual(db.q1("SELECT done FROM task_checklist WHERE id=?", (items[0]["id"],))["done"], 1)
        self.assertIn("Checklist · 1/3", html.unescape(m.get(f"/tasks/{x['id']}")[1]))
        self.assertEqual(Client("madina@mcompany.uz").post(f"/tasks/{x['id']}/checklist", {"action": "add", "body": "Begona"})[0], 403)
        m.post(f"/tasks/{x['id']}/checklist", {"action": "delete", "item": str(items[2]["id"])})
        self.assertEqual(db.q1("SELECT COUNT(*) n FROM task_checklist WHERE task_id=?", (x["id"],))["n"], 2)
        # xarajat: boshliq ko'radi, xodim - yo'q
        db.ex("INSERT INTO timelogs(user_id, department_id, task_id, work_date, hours, note, cost, created_at) VALUES (?,?,?,?,?,?,?,?)",
              (uid(USERS["member"]), did("tech"), x["id"], db.today(), 2, "t", 200000, db.now()))
        self.assertIn("Xarajat (sarflangan soat", html.unescape(h.get(f"/tasks/{x['id']}")[1]))
        self.assertNotIn("Xarajat (sarflangan soat", html.unescape(m.get(f"/tasks/{x['id']}")[1]))
        # tashlash: vazifani bergan bo'lsa ham boshliq bo'lmasa - yo'q
        st, _, loc = m.post("/tasks/new", {"goal": goal(), "title": "O'zimniki", "department": did("tech"), "status": "todo", "priority": "normal"})
        own = db.q1("SELECT * FROM tasks WHERE title=?", ("O'zimniki",))
        from app import perms
        self.assertFalse(perms.can_drop_task(db.q1("SELECT * FROM users WHERE email=?", (USERS["member"],)), own))
        self.assertTrue(perms.can_drop_task(db.q1("SELECT * FROM users WHERE email=?", (USERS["head"],)), own))
        # mijoz marjasi
        cid = db.ex("INSERT INTO clients(name, contacts, status, notes, created_at) VALUES (?,?,?,?,?)", ("Marja mijozi", "", "active", "", db.now()))
        db.ex("UPDATE tasks SET client_id=? WHERE id=?", (cid, x["id"]))
        db.ex("""INSERT INTO transactions(direction, amount, category, method, tx_date, note, status, client_id, created_at)
                 VALUES ('in', 1000000, 'other', 'cash', ?, 'x', 'posted', ?, ?)""", (db.today(), cid, db.now()))
        page = html.unescape(Client(USERS["executive"]).get(f"/sales/clients/{cid}")[1])
        self.assertIn("Marja", page)
        self.assertIn("80%", page)                                                          # (1 000 000 - 200 000) / 1 000 000


class Profile219Test(unittest.TestCase):
    def test_messenger_tabs_in_one_page(self):
        page = Client(USERS["member"]).get("/messenger")[1]
        for k in ("departments", "officers"):
            self.assertIn(f'class="mpanel" data-tab="{k}"', page)

    def test_me_page_has_avatar_form(self):
        page = html.unescape(Client(USERS["member"]).get("/me")[1])
        self.assertIn('name="action" value="avatar"', page)
        self.assertIn("Profil rasmi", page)


class FounderAvatarTest(unittest.TestCase):
    def test_founder_avatar_visible_to_everyone(self):
        f = db.q1("SELECT * FROM users WHERE email='ceo@mcompany.uz'")
        from app import files
        class Up: data = PNG
        tok = files.save_avatar(Up, None, f["avatar"])
        db.ex("UPDATE users SET avatar=? WHERE id=?", (tok, f["id"]))
        try:
            self.assertEqual(Client("madina@mcompany.uz").get(f"/users/{f['id']}/avatar")[0], 200)
            self.assertEqual(Client(USERS["member"]).get(f"/users/{f['id']}/avatar")[0], 200)
        finally:
            files.remove_file(tok)
            db.ex("UPDATE users SET avatar='' WHERE id=?", (f["id"],))


class DeptDeleteTest(unittest.TestCase):
    def test_delete_empty_department_only(self):
        a = Client(USERS["admin"])
        a.post("/departments/new", {"name": "Sinov bo'limi", "code": "sinovdel", "subdomain": "sinovdel", "color": "#123456",
                                    "logo": "company.png", "is_active": "1", "unit_type": "foundation", "pnl_kind": "cost"})
        d = db.q1("SELECT * FROM departments WHERE code='sinovdel'")
        self.assertTrue(d)
        self.assertEqual(Client(USERS["member"]).post(f"/departments/{d['id']}/delete", {})[0], 403)
        self.assertIn("Bo'limni o'chirish", html.unescape(a.get(f"/departments/{d['id']}/edit")[1]))
        a.post(f"/departments/{d['id']}/delete", {})
        self.assertFalse(db.q1("SELECT 1 FROM departments WHERE id=?", (d["id"],)))
        tech = did("tech")
        a.post(f"/departments/{tech}/delete", {})
        self.assertTrue(db.q1("SELECT 1 FROM departments WHERE id=?", (tech,)))           # xodim/vazifa bor - o'chmaydi
        self.assertIn("o'chirib bo'lmaydi", html.unescape(a.get(f"/departments/{tech}/edit")[1]))


class Mobile225Test(unittest.TestCase):
    def test_my_tasks_inbox_and_quick_accept(self):
        m, h = Client(USERS["member"]), Client(USERS["head"])
        h.post("/tasks/new", {"goal": goal(), "title": "Mobil vazifa", "department": did("tech"), "status": "todo", "priority": "normal",
                              "assignee": str(uid(USERS["member"])), "due": future(2), "done_means": "Tayyor"})
        x = db.q1("SELECT * FROM tasks WHERE title='Mobil vazifa'")
        page = html.unescape(m.get("/tasks/my")[1])
        self.assertIn("Mobil vazifa", page)
        self.assertIn("Qilyapman", page)                          # doskasiz: keyingi qadam - boshlash
        st, _, loc = m.post(f"/tasks/{x['id']}", {"status": "in_progress", "back": "my"})
        self.assertIn("/tasks/my", loc)
        self.assertEqual(db.q1("SELECT status FROM tasks WHERE id=?", (x["id"],))["status"], "in_progress")
        tp = html.unescape(m.get(f"/tasks/{x['id']}")[1])
        self.assertIn('class="stepper"', tp)
        self.assertIn("Bajardim", tp)
        self.assertNotIn("✋", tp)
        self.assertIn('class="bnav"', tp)                         # telefon uchun pastki menyu

    def test_leadership_tabs_and_channels(self):
        page = html.unescape(Client(USERS["member"]).get("/messenger")[1])
        self.assertIn(">Leaders<", page)                        # Chief yo'q - o'rniga menejerlar tabi
        self.assertEqual(db.q1("SELECT channel_url FROM departments WHERE code='sales'")["channel_url"], "https://t.me/+WEvOTVuSmYE4MzEy")
        self.assertEqual(db.setting("company_channel_url"), "https://t.me/+EWip9VLqK3U4MDZi")


class Today226Test(unittest.TestCase):
    def test_today_block_and_mobile_table_labels(self):
        page = html.unescape(Client(USERS["member"]).get("/")[1])
        self.assertIn("Bugun siz uchun", page)
        self.assertIn('class="today"', page)
        self.assertIn('data-label="', page)                     # telefonda jadval qatorlari kartaga aylanadi


class InnerCircle227Test(unittest.TestCase):
    """Inner Circle: kim qo'sha oladi, kim oylik/maxfiy ma'lumotni ko'radi, arizani kim o'chiradi."""

    def _new(self, c, email, **kw):
        f = {"first_name": "IC", "last_name": "Test", "email": email, "password": STRONG_PW, "password2": STRONG_PW,
             "rank": "4", "primary": did("tech"), "lang": "uz", "is_active": "1", "salary_paid": "1", "monthly_salary": "5000000",
             "phone": "+998901112233", "birth_date": "1995-03-14", "passport": "AB1234567", "pinfl": "12345678901234", **kw}
        return c.post_files("/users/new", f, [])

    def test_who_can_add_and_rank_escalation(self):
        self.assertEqual(Client(USERS["member"]).get("/users/new")[0], 403)          # oddiy xodim - yo'q
        h = Client(USERS["head"])                                                  # Chief Officer - o'z bo'limiga, III-V
        self.assertEqual(self._new(h, "ic1@mcompany.uz")[0], 302)
        x = db.q1("SELECT * FROM users WHERE email='ic1@mcompany.uz'")
        self.assertEqual(x["rank"], 4)
        st, page, _ = self._new(h, "ic2@mcompany.uz", rank="admin")
        self.assertEqual(st, 200)
        self.assertFalse(db.q1("SELECT 1 FROM users WHERE email='ic2@mcompany.uz'"))  # admin berolmaydi
        st, _, _ = self._new(h, "ic3@mcompany.uz", primary=did("media"))
        self.assertFalse(db.q1("SELECT 1 FROM memberships m JOIN users u ON u.id=m.user_id WHERE u.email='ic3@mcompany.uz' AND m.department_id=?",
                               (did("media"),)))                                   # boshqa bo'limga qo'sha olmaydi
        # Chief Officer maxfiy ma'lumot kiritmaydi/ko'rmaydi
        self.assertEqual(x["passport"], "")
        self.assertNotIn('name="passport"', h.get("/users/new")[1])

    def test_salary_and_private_visibility(self):
        a = Client(USERS["executive"])                                                  # demo: Founder/CEO
        self.assertEqual(self._new(a, "ic5@mcompany.uz")[0], 302)
        x = db.q1("SELECT * FROM users WHERE email='ic5@mcompany.uz'")
        self.assertEqual(x["passport"], "AB1234567")   # PINFL formadan olib tashlangan - saqlanmaydi
        sal = "5 000 000"
        fc = Client("kamola@mcompany.uz")
        fin = html.unescape(fc.get(f"/users/{x['id']}")[1])                             # Finance - oylik va maxfiy (yashirin)
        self.assertIn(sal, fin)
        self.assertIn("AB•••••67", fin)
        self.assertNotIn("AB1234567", fin)
        self.assertIn("AB1234567", html.unescape(fc.get(f"/users/{x['id']}?reveal=1")[1]))   # to'liq - bosganda, jurnalga yoziladi
        self.assertTrue(db.q1("SELECT 1 FROM audit_log WHERE entity='User' AND entity_id=? AND after_json LIKE '%private_viewed%'", (x["id"],)))
        head = html.unescape(Client(USERS["head"]).get(f"/users/{x['id']}")[1])           # o'z bo'limi boshlig'i - oylik bor, maxfiy yo'q
        self.assertIn(sal, head)
        self.assertNotIn("AB1234567", head)
        mem = html.unescape(Client("madina@mcompany.uz").get(f"/users/{x['id']}")[1])     # boshqa bo'lim xodimi
        self.assertNotIn(sal, mem)
        self.assertNotIn("AB1234567", mem)
        self.assertNotIn("1995", mem)
        self.assertIn("14-mart", mem)                                                   # tug'ilgan kun - hammaga
        self.assertNotIn("HR yozuvlari", fin)                                           # HR yozuvlari - faqat CEO va Culture
        self.assertIn("HR yozuvlari", html.unescape(a.get(f"/users/{x['id']}")[1]))
        adm = html.unescape(Client(USERS["admin"]).get(f"/users/{x['id']}")[1])             # admin - texnik: oylik va HR yo'q
        self.assertNotIn(sal, adm)
        self.assertNotIn("HR yozuvlari", adm)

    def test_request_copy_and_delete_founder_only(self):
        r = db.q1("SELECT * FROM requests ORDER BY id LIMIT 1")
        m = Client(USERS["member"])
        page = html.unescape(m.get(f"/requests/new?copy={r['id']}")[1])
        from app import perms
        if perms.can_view_request(db.q1("SELECT * FROM users WHERE email=?", (USERS["member"],)), r):
            self.assertIn(r["title"], page)
        self.assertEqual(m.post(f"/requests/{r['id']}/delete", {})[0], 403)
        self.assertEqual(Client(USERS["head"]).post(f"/requests/{r['id']}/delete", {})[0], 403)        # boshliq - yo'q
        self.assertNotIn("/delete", Client(USERS["head"]).get("/requests?box=all")[1])
        rid = db.ex("""INSERT INTO requests(number, title, description, from_department_id, to_department_id, requester_id, priority, status, kind,
                       created_at, updated_at) VALUES ('X-1','O''chiriladigan','',?,?,?,'normal','new','work',?,?)""",
                    (did("tech"), did("media"), uid(USERS["member"]), db.now(), db.now()))
        self.assertEqual(Client(USERS["admin"]).post(f"/requests/{rid}/delete", {})[0], 403)     # admin - texnik
        self.assertEqual(Client(USERS["executive"]).post(f"/requests/{rid}/delete", {})[0], 302)  # Founder/CEO
        self.assertFalse(db.q1("SELECT 1 FROM requests WHERE id=?", (rid,)))


class Fozil228Test(unittest.TestCase):
    """Fozil zinapoyasi: People team o'zgartiradi (sabab + dalil), Ustoz/Fozil - asoschi tasdiqlaydi; Away; bo'sh bo'limlar yashirin."""

    @classmethod
    def setUpClass(cls):
        OwnDepartmentOnlyTest.setUpClass()                     # HR (People team) a'zosi

    def test_rank_change_rules(self):
        target = db.q1("SELECT * FROM users WHERE email='otabek@mcompany.uz'")
        tid = db.ex("""INSERT INTO tasks(title, department_id, assignee_id, creator_id, status, priority, approved_at, created_at, updated_at)
                       VALUES ('Dalil vazifa',?,?,?,'done','normal',?,?,?)""", (did("tech"), target["id"], uid(USERS["head"]), db.now(), db.now(), db.now()))
        url = f"/users/{target['id']}/rank"
        self.assertEqual(Client(USERS["head"]).post(url, {"to": "2", "reason": "Juda yaxshi ishladi", "evidence": str(tid)})[0], 403)
        hr = Client("hrtest@mcompany.uz")
        hr.post(url, {"to": "2", "reason": "qisqa", "evidence": str(tid)})                          # sabab qisqa - o'zgarmaydi
        self.assertEqual(db.q1("SELECT fozil FROM users WHERE id=?", (target["id"],))["fozil"], 1)
        hr.post(url, {"to": "2", "reason": "Mustaqil topshirib boryapti"})                         # dalilsiz - o'zgarmaydi
        self.assertEqual(db.q1("SELECT fozil FROM users WHERE id=?", (target["id"],))["fozil"], 1)
        hr.post(url, {"to": "2", "reason": "Mustaqil topshirib boryapti", "evidence": str(tid)})
        self.assertEqual(db.q1("SELECT fozil FROM users WHERE id=?", (target["id"],))["fozil"], 2)
        hr.post(url, {"to": "4", "reason": "Shogirdlarni o'stirdi", "evidence": str(tid)})           # Ustoz - asoschi tasdig'i
        self.assertEqual(db.q1("SELECT fozil FROM users WHERE id=?", (target["id"],))["fozil"], 2)
        h = db.q1("SELECT * FROM rank_history WHERE user_id=? AND status='pending'", (target["id"],))
        self.assertTrue(h)
        self.assertEqual(hr.post(f"/users/{target['id']}/rank/{h['id']}", {"decision": "approve"})[0], 403)
        f = db.q1("SELECT * FROM users WHERE id=?", (perms_mod().founder_id(),))
        Client(f["email"]).post(f"/users/{target['id']}/rank/{h['id']}", {"decision": "approve"})
        self.assertEqual(db.q1("SELECT fozil FROM users WHERE id=?", (target["id"],))["fozil"], 4)
        page = html.unescape(Client("madina@mcompany.uz").get(f"/users/{target['id']}")[1])
        self.assertIn("Ustoz · hozir", page)                                                       # rank yo'li - hammaga

    def test_away_and_groups(self):
        m = db.q1("SELECT * FROM users WHERE email=?", (USERS["member"],))
        c = Client(USERS["member"])
        self.assertEqual(c.post(f"/users/{uid('madina@mcompany.uz')}/away", {"status": "away", "until": db.today()})[0], 403)  # boshqaniki - yo'q
        c.post(f"/users/{m['id']}/away", {"status": "away", "until": db.today(), "note": "Imtihon"})
        page = html.unescape(Client("madina@mcompany.uz").get("/users")[1])
        row = re.search(r"Bekzod Yusupov.*?ic-ct", page, re.S).group(0)
        self.assertIn("Yo'q", row)
        self.assertIn("Imtihon", row)
        c.post(f"/users/{m['id']}/away", {"status": "free", "note": "Yangi ishga tayyorman"})       # qo'lda Bo'sh + sabab
        row = re.search(r"Bekzod Yusupov.*?ic-ct", html.unescape(Client("madina@mcompany.uz").get("/users")[1]), re.S).group(0)
        self.assertIn("Yangi ishga tayyorman", row)
        self.assertEqual(Client(USERS["head"]).post(f"/users/{m['id']}/away", {"status": ""})[0], 302)   # Chief Officer - mumkin
        x = db.q1("SELECT status_override, away_until FROM users WHERE id=?", (m["id"],))
        self.assertEqual((x["status_override"], x["away_until"]), ("", None))
        # Ish tabi: yuklama hammaga, topshirilgan ball - faqat o'zi/boshliq/asoschi
        wk = html.unescape(Client("madina@mcompany.uz").get("/users?tab=work")[1])
        self.assertIn("Faol vazifalar", wk)
        self.assertIn("Bekzod Yusupov", wk)
        # a'zosi yo'q bo'lim guruh sifatida chiqmaydi
        empty = db.ex("INSERT INTO departments(name, code, subdomain, color, logo, is_active, created_at) VALUES ('Bo''sh bo''lim','bosh228','bosh228','#123456','company.png',1,?)", (db.now(),))
        self.assertNotIn("Bo'sh bo'lim", html.unescape(Client(USERS["admin"]).get("/users")[1]).split('class="ic-list')[1])
        db.ex("DELETE FROM departments WHERE id=?", (empty,))


def perms_mod():
    from app import perms
    return perms


class BottleneckDeleteTest(unittest.TestCase):
    def test_only_founder_can_remove(self):
        bid = db.ex("INSERT INTO bottlenecks(title, description, owner_id, status, started_at, created_by, created_at) VALUES ('O''chiriladigan','',NULL,'open',?,NULL,?)",
                    (db.today(), db.now()))
        tid = db.ex("""INSERT INTO tasks(title, department_id, status, priority, bottleneck_id, created_at, updated_at)
                       VALUES ('BN o''chirish vazifasi',?,'todo','normal',?,?,?)""", (did("tech"), bid, db.now(), db.now()))
        self.assertEqual(Client(USERS["head"]).post(f"/bottlenecks/{bid}/delete", {})[0], 403)
        self.assertEqual(Client(USERS["admin"]).post(f"/bottlenecks/{bid}/delete", {})[0], 403)
        self.assertIn(f"/bottlenecks/{bid}/delete", Client(USERS["executive"]).get("/bottlenecks")[1])
        self.assertEqual(Client(USERS["executive"]).post(f"/bottlenecks/{bid}/delete", {})[0], 302)
        self.assertFalse(db.q1("SELECT 1 FROM bottlenecks WHERE id=?", (bid,)))
        self.assertIsNone(db.q1("SELECT bottleneck_id FROM tasks WHERE id=?", (tid,))["bottleneck_id"])   # vazifa qoldi


class WelcomeLangTest(unittest.TestCase):
    def test_lang_link_after_login(self):
        c = Client(USERS["member"])
        try:
            page = c.get("/welcome?lang=ru&next=%2F")[1]
            self.assertIn('lang="ru"', page)
            self.assertEqual(db.q1("SELECT lang FROM users WHERE email=?", (USERS["member"],))["lang"], "ru")
        finally:
            db.ex("UPDATE users SET lang='uz' WHERE email=?", (USERS["member"],))


class Logos231Test(unittest.TestCase):
    def test_new_logos(self):
        for code, fn in (("office", "m-council.png"), ("culture", "m-culture.png"), ("venture", "m-venture.png")):
            d = db.q1("SELECT logo FROM departments WHERE code=?", (code,))
            if d:
                self.assertEqual(d["logo"], fn)
        page = Client(USERS["executive"]).get("/messenger")[1]
        self.assertIn("/static/logos/m-council.png?v=", page)


class TitleTranslationTest(unittest.TestCase):
    def test_ppl_title_editable(self):
        from app import i18n
        old = db.q1("SELECT * FROM translations WHERE key='ppl.title'")
        try:
            db.ex("UPDATE translations SET uz='Ichki Doira · {n}', is_custom=1 WHERE key='ppl.title'")
            i18n.reload()
            page = Client(USERS["executive"]).get("/users")[1]
            self.assertIn("Ichki Doira ·", page)
        finally:
            db.ex("UPDATE translations SET uz=?, is_custom=? WHERE key='ppl.title'", (old["uz"], old["is_custom"]))
            i18n.reload()


class FeedbackHideTest(unittest.TestCase):
    def test_hide_only_for_self(self):
        ceo = uid(USERS["executive"])
        db.ex("DELETE FROM feedback WHERE author_id=?", (uid(USERS["member"]),))
        Client(USERS["member"]).post(f"/messenger/to/{ceo}", {"body": "Yashirish testi 39 uchun xabar"})
        f = db.q1("SELECT * FROM feedback WHERE body LIKE '%Yashirish testi 39 uchun xabar'")
        ex = Client(USERS["executive"])
        self.assertIn("Yashirish testi 39", ex.get("/messenger/inbox")[1])
        self.assertEqual(ex.post(f"/messenger/{f['id']}/hide", {})[0], 302)
        self.assertNotIn("Yashirish testi 39", ex.get("/messenger/inbox")[1])
        self.assertIn("Yashirish testi 39", Client(USERS["member"]).get("/messenger/sent")[1])   # muallifda qoladi
        self.assertIsNotNone(db.q1("SELECT 1 FROM feedback WHERE id=?", (f["id"],)))            # bazadan o'chmaydi
        self.assertEqual(Client(USERS["head"]).post(f"/messenger/{f['id']}/hide", {})[0], 403)  # begona - yo'q
        self.assertIn('class="rq-bar"', ex.get("/requests")[1])


class FounderMessageLimitTest(unittest.TestCase):
    def test_min_length_and_daily_limit(self):
        ceo = uid(USERS["executive"])
        c = Client("otabek@mcompany.uz")
        db.ex("DELETE FROM feedback WHERE author_id=?", (uid("otabek@mcompany.uz"),))
        _, page, _ = c.post(f"/messenger/to/{ceo}", {"body": "qisqa xabar"})
        self.assertIn("flash err", page)
        for i in range(3):
            self.assertEqual(c.post(f"/messenger/to/{ceo}", {"body": f"Jiddiy masala haqida xabar raqami {i}"})[0], 302)
        st, page, _ = c.post(f"/messenger/to/{ceo}", {"body": "To'rtinchi xabar bugun yuborilmasligi kerak"})
        self.assertEqual(st, 200)
        self.assertIn("flash err", page)


class PassportFileTest(unittest.TestCase):
    def test_dates_scan_upload_and_access(self):
        ceo = Client(USERS["executive"])
        target = uid("madina@mcompany.uz")
        page = ceo.get(f"/users/{target}/edit")[1]
        self.assertNotIn('name="passport_issued"', page)   # olib tashlangan
        self.assertNotIn('name="pinfl"', page)
        self.assertIn('name="passport_file"', page)
        self.assertNotIn('name="falco_level"', page)
        x = db.q1("SELECT * FROM users WHERE id=?", (target,))
        form = {"first_name": x["first_name"] or "Madina", "last_name": x["last_name"] or "Qodirova", "email": x["email"],
                "rank": str(x["rank"] or 4), "primary": str(did("media")), "phone": x["phone"] or "", "lang": "uz", "is_active": "1",
                "passport": "AA1234567", "passport_issued": "2020-01-10", "passport_expires": "2030-01-09", "salary_paid": "1",
                "monthly_salary": str(int(x["monthly_salary"] or 0)), "profession": x["profession"] or "", "level": x["level"] or "",
                "telegram": x["telegram"] or "", "birth_date": x["birth_date"] or "", "address": x["address"] or "",
                "capacity": str(x["capacity"] or 5), "salary_start": x["salary_start"] or ""}
        sec = db.q1("SELECT department_id FROM memberships WHERE user_id=? AND is_primary=0", (target,))
        if sec:
            form["secondary"] = str(sec["department_id"])
        st, body, _ = ceo.post_files(f"/users/{target}/edit", form, [("passport_file", "pass.png", PNG)])
        self.assertEqual(st, 302)
        y = db.q1("SELECT * FROM users WHERE id=?", (target,))
        self.assertEqual((y["passport"], y["passport_file_mime"]), ("AA1234567", "image/png"))
        self.assertEqual(ceo.get(f"/users/{target}/passport")[0], 200)
        self.assertEqual(Client(USERS["member"]).get(f"/users/{target}/passport")[0], 404)        # oddiy xodim - yo'q
        self.assertTrue(db.q1("SELECT 1 FROM audit_log WHERE entity='User' AND entity_id=? AND after_json LIKE '%passport_file_viewed%'", (target,)))


def _strip(html):
    return re.sub(r"<aside.*?</aside>|<header.*?</header>", "", html, flags=re.S)


def describe(html, path):
    body = _strip(html)
    rows = len(re.findall(r"<tr>", body)) - len(re.findall(r"<thead>", body))
    costs = len(re.findall(r"\d so'm", body))
    locks = body.count("🔒")
    cards = len(re.findall(r'class="(?:dcard|kc|vcard)"', body))
    parts = []
    if cards:
        parts.append(f"{cards} karta")
    if rows > 0:
        parts.append(f"{rows} qator")
    parts.append(f"{costs} ta narx/xarajat")
    if locks:
        parts.append(f"{locks} ta 🔒 yashirin")
    return ", ".join(parts)


class VentureTeamTest(unittest.TestCase):
    """Venture jamoasi: har venture o'z menejer(lar)i va a'zolariga ega; M Venture ichida messengerda ko'rinadi."""

    def _ven(self):
        vid = db.q1("SELECT id FROM ventures ORDER BY id LIMIT 1")["id"]
        db.ex("UPDATE ventures SET lead_department_id=?, status='active' WHERE id=?", (did("venture"), vid))
        db.ex("DELETE FROM venture_members WHERE venture_id=?", (vid,))
        return vid

    def test_max_five_members(self):
        vid = self._ven()
        a = Client(USERS["executive"])
        # 5 ta a'zo qo'shamiz
        ids = [r["id"] for r in db.q("SELECT id FROM users WHERE role!='admin' AND is_active=1 ORDER BY id LIMIT 6")]
        for i in ids[:5]:
            a.post(f"/ventures/{vid}/members", {"user": str(i)})
        self.assertEqual(db.q1("SELECT COUNT(*) c FROM venture_members WHERE venture_id=?", (vid,))["c"], 5)
        # 6-chisi qo'shilmaydi
        a.post(f"/ventures/{vid}/members", {"user": str(ids[5])})
        self.assertEqual(db.q1("SELECT COUNT(*) c FROM venture_members WHERE venture_id=?", (vid,))["c"], 5)
        self.assertFalse(db.q1("SELECT 1 FROM venture_members WHERE venture_id=? AND user_id=?", (vid, ids[5])))
        # Mavjud a'zoni menejer qilish (yangi qo'shish emas) - to'la bo'lsa ham ishlaydi
        a.post(f"/ventures/{vid}/members", {"user": str(ids[0]), "is_manager": "1"})
        self.assertEqual(db.q1("SELECT is_manager FROM venture_members WHERE venture_id=? AND user_id=?", (vid, ids[0]))["is_manager"], 1)

    def test_add_remove_members_and_perms(self):
        vid = self._ven()
        a = Client(USERS["executive"])                               # Founder - ventureларни boshqaradi
        mgr, mem = uid("jasur@mcompany.uz"), uid("bekzod@mcompany.uz")
        self.assertEqual(a.post(f"/ventures/{vid}/members", {"user": str(mgr), "is_manager": "1"})[0], 302)
        self.assertEqual(a.post(f"/ventures/{vid}/members", {"user": str(mem)})[0], 302)
        rows = {r["user_id"]: r["is_manager"] for r in db.q("SELECT user_id, is_manager FROM venture_members WHERE venture_id=?", (vid,))}
        self.assertEqual(rows.get(mgr), 1)
        self.assertEqual(rows.get(mem), 0)
        # oddiy xodim a'zo qo'sha olmaydi
        self.assertEqual(Client(USERS["member"]).post(f"/ventures/{vid}/members", {"user": str(mem)})[0], 403)
        # olib tashlash
        self.assertEqual(a.post(f"/ventures/{vid}/members/{mem}/remove", {})[0], 302)
        self.assertFalse(db.q1("SELECT 1 FROM venture_members WHERE venture_id=? AND user_id=?", (vid, mem)))

    def test_venture_shows_in_messenger_under_m_venture(self):
        vid = self._ven()
        v = db.q1("SELECT name FROM ventures WHERE id=?", (vid,))
        db.ex("INSERT INTO venture_members(venture_id, user_id, is_manager, created_at) VALUES (?,?,1,?)",
              (vid, uid("jasur@mcompany.uz"), db.now()))
        _, page, _ = Client(USERS["member"]).get("/messenger")
        self.assertIn('class="ccard vcard"', page)                   # venture kartasi
        self.assertIn(v["name"], page)                               # venture nomi
        self.assertIn("Jasur Tursunov", page)                        # menejer nomi
        self.assertIn(f"/requests/new?to={did('venture')}&amp;venture={vid}", page)   # ariza M Venture'ga, venture tanlangan

    def test_venture_member_can_view_detail(self):
        vid = self._ven()
        # boshqa bo'lim xodimi - sardor (marketing), venture'ga tegishli emas
        outsider = "sardor@mcompany.uz"
        db.ex("INSERT INTO venture_members(venture_id, user_id, is_manager, created_at) VALUES (?,?,0,?)",
              (vid, uid(outsider), db.now()))
        self.assertEqual(Client(outsider).get(f"/ventures/{vid}")[0], 200)   # a'zo bo'lgani uchun ko'radi
        db.ex("DELETE FROM venture_members WHERE venture_id=? AND user_id=?", (vid, uid(outsider)))


class PersonalTaskTest(unittest.TestCase):
    """Shaxsiy vazifa (faqat men) va o'ziga task berish."""

    def _goal(self):
        s = db.q1("SELECT id FROM seats WHERE status!='reserve' LIMIT 1")
        return f"seat:{s['id']}"

    def test_founder_can_self_assign(self):
        # Founder hech qaysi bo'limga a'zo emas, lekin o'ziga vazifa bera oladi
        me = uid(USERS["executive"])
        dept = did("tech")
        Client(USERS["executive"]).post("/tasks/new", {
            "title": "Founder ozi task", "done_means": "tugadi deb", "department": str(dept), "goal": self._goal(),
            "assignee": str(me), "status": "todo", "priority": "normal", "visibility": "team", "size": "M", "estimate": "0", "notify": "off"})
        tk = db.q1("SELECT id, assignee_id FROM tasks WHERE title='Founder ozi task'")
        self.assertIsNotNone(tk)
        self.assertEqual(tk["assignee_id"], me)
        self.assertIn("Founder ozi task", Client(USERS["executive"]).get("/tasks/my")[1])

    def test_private_task_no_goal_and_hidden(self):
        me = uid(USERS["member"])
        dept = did("tech")
        Client(USERS["member"]).post("/tasks/new", {
            "title": "Mening shaxsiy", "done_means": "", "department": str(dept), "goal": "",
            "assignee": "", "status": "todo", "priority": "normal", "visibility": "private", "size": "M", "estimate": "0", "notify": "off"})
        tk = db.q1("SELECT id, visibility, assignee_id, seat_id FROM tasks WHERE title='Mening shaxsiy'")
        self.assertIsNotNone(tk)                           # maqsadsiz ham yaratildi
        self.assertEqual(tk["visibility"], "private")
        self.assertEqual(tk["assignee_id"], me)            # o'ziga biriktirildi
        self.assertIn("Mening shaxsiy", Client(USERS["member"]).get("/tasks/my")[1])
        # Boshqa odam (hatto boshliq ham) ko'rmaydi
        self.assertEqual(Client(USERS["head"]).get(f"/tasks/{tk['id']}")[0], 403)
        self.assertNotIn("Mening shaxsiy", Client(USERS["head"]).get("/tasks/all")[1])
        self.assertNotIn("Mening shaxsiy", Client(USERS["executive"]).get("/tasks/all")[1])


class VentureSecretTest(unittest.TestCase):
    """Venture maxfiy ma'lumotlari: faqat asoschi/menejer, audit parolni oshkor qilmaydi."""

    def _ven(self):
        vid = db.q1("SELECT id FROM ventures ORDER BY id LIMIT 1")["id"]
        db.ex("UPDATE ventures SET lead_department_id=?, status='active' WHERE id=?", (did("venture"), vid))
        db.ex("DELETE FROM venture_members WHERE venture_id=?", (vid,))
        db.ex("INSERT INTO venture_members(venture_id,user_id,is_manager,created_at) VALUES (?,?,1,?)",
              (vid, uid("jasur@mcompany.uz"), db.now()))
        return vid

    def test_add_view_gated_and_no_leak(self):
        vid = self._ven()
        a = Client(USERS["executive"])
        self.assertEqual(a.post(f"/ventures/{vid}/secrets", {"label": "Bank", "username": "acc1", "secret": "topsecret9", "url": "", "note": ""})[0], 302)
        s = db.q1("SELECT secret FROM venture_secrets WHERE venture_id=?", (vid,))
        self.assertEqual(s["secret"], "topsecret9")
        html = a.get(f"/ventures/{vid}")[1]
        self.assertIn('type="password" value="topsecret9"', html)          # niqoblangan
        # Audit jurnali parolning o'zini saqlamaydi
        rows = db.q("SELECT after_json, before_json FROM audit_log WHERE entity='VentureSecret'")
        self.assertFalse(any("topsecret9" in ((r["after_json"] or "") + (r["before_json"] or "")) for r in rows))

    def test_manager_sees_non_manager_does_not(self):
        from app import perms
        vid = self._ven()
        # jasur - menejer: ko'radi
        self.assertTrue(perms.can_view_venture_secret(db.q1("SELECT * FROM users WHERE email='jasur@mcompany.uz'"),
                                                       db.q1("SELECT * FROM ventures WHERE id=?", (vid,))))
        # oddiy a'zo (menejer emas): ko'rmaydi
        db.ex("INSERT INTO venture_members(venture_id,user_id,is_manager,created_at) VALUES (?,?,0,?)",
              (vid, uid(USERS["member"]), db.now()))
        self.assertFalse(perms.can_view_venture_secret(db.q1("SELECT * FROM users WHERE email=?", (USERS["member"],)),
                                                        db.q1("SELECT * FROM ventures WHERE id=?", (vid,))))


class VentureFormTest(unittest.TestCase):
    """Venture formasi: logo yuklash maydoni, eski logo ro'yxati yo'q, havolalar."""

    def test_logo_upload_and_links_fields(self):
        html = Client(USERS["executive"]).get("/ventures/new")[1]
        self.assertIn('name="logo_file"', html)            # fayl yuklash
        self.assertIn('type="file"', html)
        self.assertNotIn('<select name="logo">', html)     # eski logo ro'yxati yo'q
        self.assertIn('name="instagram"', html)
        self.assertIn('name="telegram"', html)
        self.assertIn('name="channel"', html)


class StaleSeatsTest(unittest.TestCase):
    """O'chirilgan bo'lim o'rinlari (seat) maqsad ro'yxatidan tushadi."""

    def test_orphan_seat_hidden_from_goals(self):
        from app import goals
        # Mavjud o'rinni "yetim" qilamiz (bo'limi o'chirilgandek): unit_id=NULL, tuzilmaviy emas
        s = db.q1("SELECT id, code, unit_id, status FROM seats WHERE code NOT IN ('ceo','coo','chief_of_staff','capital') AND unit_id IS NOT NULL LIMIT 1")
        db.ex("UPDATE seats SET unit_id=NULL WHERE id=?", (s["id"],))
        try:
            ids = [r["id"] for r in goals._rows(db.q1("SELECT * FROM users WHERE email=?", (USERS["executive"],)))[0]]
            self.assertNotIn(s["id"], ids)                 # yetim o'rin chiqmaydi
            # tuzilmaviy o'rin (ceo) esa doim chiqadi
            ceo = db.q1("SELECT id FROM seats WHERE code='ceo'")
            if ceo:
                self.assertIn(ceo["id"], ids)
        finally:
            db.ex("UPDATE seats SET unit_id=? WHERE id=?", (s["unit_id"], s["id"]))


class ManagerRequestRoutingTest(unittest.TestCase):
    """Ariza bo'lim MENEJERIGA (head_seat egasi) tushadi - boshliq 'is_head' alohida belgilanmagan bo'lsa ham."""

    def setUp(self):
        from app import rq2
        self.rq2 = rq2
        self.tech = did("tech")
        self.sales = did("sales")
        seat = db.q1("SELECT head_seat_id FROM departments WHERE id=?", (self.tech,))["head_seat_id"]
        self.mgr = db.q1("SELECT owner_id FROM seats WHERE id=?", (seat,))["owner_id"]
        # Asl holatni saqlab qo'yamiz (tearDown'da tiklash uchun - umumiy bazani buzmaslik)
        self._saved_mem = [(m["id"], m["is_head"]) for m in db.q("SELECT id, is_head FROM memberships WHERE department_id=?", (self.tech,))]
        self._saved_usr = db.q1("SELECT role, rank FROM users WHERE id=?", (self.mgr,))
        # M Tech'da is_head yo'q; menejer = head_seat egasi (role=member, rank IV) - jonli holat
        db.ex("UPDATE memberships SET is_head=0 WHERE department_id=?", (self.tech,))
        db.ex("UPDATE users SET role='member', rank=4 WHERE id=?", (self.mgr,))
        # Oddiy a'zo (menejer emas, head_seat egasi emas)
        self.member = db.q1("""SELECT x.id FROM memberships m JOIN users x ON x.id=m.user_id
                               WHERE m.department_id=? AND x.id!=? AND x.role='member' LIMIT 1""", (self.tech, self.mgr))["id"]
        req = db.q1("SELECT user_id FROM memberships WHERE department_id=? LIMIT 1", (self.sales,))["user_id"]
        now = db.now()
        db.ex("DELETE FROM requests WHERE number='TECH-7777'")
        self.rid = db.ex("""INSERT INTO requests(number,title,description,done_when,from_department_id,to_department_id,
                            requester_id,status,priority,created_at,updated_at,stage_changed_at)
                            VALUES('TECH-7777',?,?,?,?,?,?,'new','normal',?,?,?)""",
                         ("Katta sarlavha ariza matni bu", "kerak bo'lgan narsa tafsiloti", "tugadi deganda", self.sales, self.tech, req, now, now, now))
        self.rq2.recompute(self.rid)

    def tearDown(self):
        for mid, ih in self._saved_mem:
            db.ex("UPDATE memberships SET is_head=? WHERE id=?", (ih, mid))
        db.ex("UPDATE users SET role=?, rank=? WHERE id=?", (self._saved_usr["role"], self._saved_usr["rank"], self.mgr))
        db.ex("DELETE FROM requests WHERE number='TECH-7777'")

    def test_request_waits_on_manager_not_founder(self):
        from app import perms
        r = db.q1("SELECT * FROM requests WHERE id=?", (self.rid,))
        self.assertEqual(r["waiting_on_user_id"], self.mgr)                 # menejerga, asoschiga emas
        self.assertNotEqual(r["waiting_on_user_id"], perms.founder_id())
        self.assertIn(self.mgr, self.rq2.heads(self.tech))

    def test_manager_can_accept_member_cannot(self):
        r = db.q1("SELECT * FROM requests WHERE id=?", (self.rid,))
        mgr = db.q1("SELECT * FROM users WHERE id=?", (self.mgr,))
        member = db.q1("SELECT * FROM users WHERE id=?", (self.member,))
        self.assertTrue(self.rq2.can(mgr, r, "assign")[0])                 # menejer qabul qila oladi
        self.assertIn(self.tech, self.rq2.my_depts(mgr))
        self.assertFalse(self.rq2.can(member, r, "assign")[0])             # oddiy a'zo qabul qila olmaydi
        self.assertNotIn(self.tech, self.rq2.my_depts(member))


def build_report(path):
    ids = {"tech": did("tech"), "media": did("media")}
    who = {"admin": "Tizim Administratori", "executive": "Aziz Karimov (rahbariyat)",
           "head": "Jasur Tursunov (M Tech boshlig'i)", "member": "Bekzod Yusupov (M Tech xodimi, 2-bo'lim: Media)"}
    lines = ["# Ruxsatlar testi hisoboti", "",
             "Avtomatik yaratildi: `python3 -m tests.test_permissions`. Har bir rol bilan tizimga kirib, har bir ekran ochildi.", "",
             "Belgilar: **200** — ochiladi, **403** — ruxsat yo'q. \"narx/xarajat\" — sahifada ko'ringan so'mdagi summalar soni; "
             "🔒 — yashirilgan soatlik narx.", ""]
    lines.append("| Ekran | " + " | ".join(f"{r}" for r in USERS) + " |")
    lines.append("|---|" + "---|" * len(USERS))
    clients = {r: Client(e) for r, e in USERS.items()}
    for title, p in SCREENS:
        url = p.format(**ids)
        cells = []
        for r, c in clients.items():
            st, html, _ = c.get(url)
            if st == 302 and "/open" in url:
                cells.append("**302** → `os.falco.uz/sso?token=…`")
            else:
                cells.append(f"**{st}** — {describe(html, url)}" if st == 200 else f"**{st}**")
        lines.append(f"| {title} | " + " | ".join(cells) + " |")
    lines += ["", "Foydalanuvchilar:", ""] + [f"- **{r}** — {who[r]}, `{e}`" for r, e in USERS.items()]
    suite = unittest.defaultTestLoader.loadTestsFromModule(sys.modules[__name__])
    res = unittest.TestResult()
    suite.run(res)
    lines += ["", "## Tekshiruvlar natijasi", "",
              f"Jami: **{res.testsRun}** test, xato: **{len(res.failures) + len(res.errors)}**.", ""]
    failed = {str(t[0]) for t in res.failures + res.errors}
    for t in unittest.defaultTestLoader.loadTestsFromModule(sys.modules[__name__]):
        for case in t:
            doc = (case._testMethodDoc or case.__class__.__doc__ or "").strip().split("\n")[0]
            mark = "❌" if str(case) in failed else "✅"
            lines.append(f"- {mark} `{case.__class__.__name__}.{case._testMethodName}` {('— ' + doc) if doc else ''}")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    for f, tb in res.failures + res.errors:
        print(f, tb)
    return res


if __name__ == "__main__":
    out = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "docs", "PERMISSION_TEST.md")
    r = build_report(out)
    print(f"{r.testsRun} test, {len(r.failures) + len(r.errors)} xato -> {out}")
