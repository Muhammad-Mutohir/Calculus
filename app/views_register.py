"""Ro'yxatdan o'tish: ariza -> admin yoki tanlangan bo'lim boshlig'i tasdiqlaydi -> xodim tizimga kiradi.

Himoya:
  - CSRF (sessiyadan oldingi token) va Origin tekshiruvi (web.py)
  - Imzolangan forma vaqti: 3 soniyadan tez yuborilsa yoki imzo soxta bo'lsa - bot; yashirin "honeypot" maydon
  - Chastota cheklovi: bitta IP dan soatiga MOS_REGISTRATION_PER_HOUR ta ariza, umumiy - 20 barobar
  - Email mavjudligi oshkor qilinmaydi: band email ham, yangisi ham bir xil javob va bir xil vaqt oladi
  - Kuchli parol siyosati (security.py); parol faqat xesh holida, ariza ko'rib chiqilgach u ham o'chiriladi
  - Ruxsat etilgan email domenlari (MOS_REGISTRATION_DOMAINS); yangi xodim har doim "member" roli bilan yaratiladi
"""
import re

from . import config, db, perms, security, ui
from .i18n import LANGS, t
from .perms import require
from .web import HTTPError, Redirect, check_pre_csrf, esc, hash_password, link, pre_csrf, qs, route

MIN_FILL_SECONDS = 3
MAX_FORM_AGE = 2 * 3600
_EMAIL_RX = re.compile(r"^[a-z0-9._%+\-]{1,64}@(?:[a-z0-9](?:[a-z0-9\-]{0,61}[a-z0-9])?\.)+[a-z]{2,24}$")
_NAME_RX = re.compile(r"^[^\W\d_]+(?:[ '\-.ʻʼ‘’`][^\W\d_]*)*$")
_PHONE_RX = re.compile(r"^\+?[\d\s()\-]{7,20}$")


def registration_open():
    """.env dagi MOS_ALLOW_REGISTRATION=0 - butunlay o'chiq; admin paneldagi allow_registration=0 - vaqtincha yopiq."""
    # MOS 2.0: ro'yxatdan o'tish yo'q (brief: "No sign-up"). Xodimlarni admin qo'shadi.
    return False


def _depts():
    return ui.form_depts(staffing=True)


def _approvers(dept_id):
    ids = {r["id"] for r in db.q("SELECT id FROM users WHERE role='admin' AND is_active=1")}
    if dept_id:
        ids |= {r["user_id"] for r in db.q("""SELECT m.user_id FROM memberships m JOIN users x ON x.id=m.user_id
                                              WHERE m.department_id=? AND m.is_head=1 AND x.is_active=1""", (dept_id,))}
    return ids


def _lang(user_id):
    r = db.q1("SELECT lang FROM users WHERE id=?", (user_id,))
    return (r["lang"] if r else None) or "uz"


def _lang_qs(req):
    return "" if req.lang == "uz" else "?" + qs(lang=req.lang)


def _validate(req, v, pw, pw2, depts):
    """{maydon: xato matni}. Bo'sh lug'at - hammasi to'g'ri."""
    e = {}
    letters = sum(ch.isalpha() for ch in v["full_name"])
    if not (3 <= len(v["full_name"]) <= 100) or letters < 3 or not _NAME_RX.match(v["full_name"]):
        e["full_name"] = t(req, "reg.err_name")
    if len(v["email"]) > 254 or not _EMAIL_RX.match(v["email"]):
        e["email"] = t(req, "reg.err_email")
    elif config.REGISTRATION_DOMAINS:
        dom = v["email"].rsplit("@", 1)[1]
        if not any(dom == d.lstrip(".") or dom.endswith("." + d.lstrip(".")) for d in config.REGISTRATION_DOMAINS):
            e["email"] = t(req, "reg.err_domain", domains=", ".join(config.REGISTRATION_DOMAINS))
    if v["phone"] and not _PHONE_RX.match(v["phone"]):
        e["phone"] = t(req, "reg.err_phone")
    if v["department"] not in {d["id"] for d in depts}:
        e["department"] = t(req, "reg.err_dept")
    problem = security.password_problem(pw, v["email"], v["full_name"])
    if problem:
        e["password"] = t(req, problem)
    elif pw != pw2:
        e["password2"] = t(req, "me.err_match")
    if req.form.get("consent") != "1":
        e["consent"] = t(req, "reg.err_consent")
    if req.form.get("ip_consent") != "1":
        e["ip_consent"] = t(req, "reg.err_ip_consent")
    return e


def _submit(req, v, pw):
    """Arizani saqlaydi. Email band bo'lsa jim o'tadi (javob va vaqt bir xil - email borligini bilib bo'lmaydi)."""
    pw_hash = hash_password(pw)  # har doim hisoblanadi: javob vaqti email band-bo'shligiga bog'liq bo'lmasin
    email = v["email"]
    if db.q1("""SELECT 1 FROM users WHERE lower(email)=?
                UNION ALL SELECT 1 FROM signups WHERE lower(email)=? AND status='pending' LIMIT 1""", (email, email)):
        db.audit(None, "Signup", None, None, {"event": "duplicate", "email": email, "ip": req.ip})
        return
    ua = req.environ.get("HTTP_USER_AGENT", "")[:300]
    sid = db.ex("""INSERT INTO signups(full_name, email, phone, department_id, password_hash, lang, ip, user_agent, ip_consent, created_at)
                   VALUES (?,?,?,?,?,?,?,?,1,?)""",
                (v["full_name"], email, v["phone"], v["department"], pw_hash, req.lang, req.ip, ua, db.now()))
    db.audit(None, "Signup", sid, None, {"event": "submitted", "full_name": v["full_name"], "email": email,
                                         "department_id": v["department"], "ip": req.ip})
    dname = db.q1("SELECT name FROM departments WHERE id=?", (v["department"],))["name"]
    for a in _approvers(v["department"]):
        db.notify(a, t(_lang(a), "notif.signup", name=v["full_name"], dept=dname), "/signups")


# =====================================================================
#  RO'YXATDAN O'TISH (ochiq sahifa)
# =====================================================================
@route("/register", methods=("GET", "POST"), login=False)
def register(req):
    if not registration_open():
        raise HTTPError(404)
    if req.user:
        raise Redirect("/")
    lang = req.query.get("lang") or req.form.get("lang")
    if lang in LANGS:
        req.lang = lang
    depts = _depts()
    v = {"full_name": "", "email": "", "phone": "", "department": None}
    errors, top = {}, ""
    if req.method == "POST":
        v = {"full_name": " ".join(req.f("full_name").split())[:120], "email": req.f("email").lower()[:300],
             "phone": " ".join(req.f("phone").split())[:30], "department": req.fi("department")}
        pw, pw2 = req.form.get("password", ""), req.form.get("password2", "")
        age = security.form_age(req.form.get("stamp"))
        ip_key = "reg:ip:" + req.ip
        if not check_pre_csrf(req) or age is None or age > MAX_FORM_AGE:
            top = t(req, "login.expired")
        elif security.is_blocked(ip_key) or security.is_blocked("reg:all"):
            top = t(req, "reg.err_rate")
        elif req.form.get("website") or age < MIN_FILL_SECONDS:
            # Bot: unga muvaffaqiyat ko'rsatiladi, lekin hech narsa saqlanmaydi
            db.audit(None, "Signup", None, None, {"event": "blocked_bot", "ip": req.ip})
            raise Redirect("/register/done" + _lang_qs(req))
        else:
            errors = _validate(req, v, pw, pw2, depts)
            if errors:
                top = t(req, "reg.err_fix")
            elif security.hit_limit(ip_key, config.REGISTRATION_PER_HOUR, 3600) or \
                    security.hit_limit("reg:all", config.REGISTRATION_PER_HOUR * 20, 3600):
                top = t(req, "reg.err_rate")
            else:
                _submit(req, v, pw)
                raise Redirect("/register/done" + _lang_qs(req))

    def fld(name, label, inner, hint=""):
        err = errors.get(name)
        note = f'<em class="ferr" id="e-{name}">{esc(err)}</em>' if err else (f"<em>{esc(hint)}</em>" if hint else "")
        return f'<label class="fld{" bad" if err else ""}"><span>{esc(label)}</span>{inner}{note}</label>'

    def inv(name):
        return f' aria-invalid="true" aria-describedby="e-{name}"' if name in errors else ""

    company = db.setting("company_name", "M Company")
    langs = " · ".join(f'<a href="/register{"" if k == "uz" else "?" + qs(lang=k)}" hreflang="{k}"'
                       f'{" aria-current=page" if k == req.lang else ""}>{k.upper()}</a>' for k in LANGS)
    steps = "".join(f'<li><b>{i}</b><div><strong>{esc(t(req, f"reg.step{i}"))}</strong><span>{esc(t(req, f"reg.step{i}_d"))}</span></div></li>'
                    for i in (1, 2, 3))
    dept_opts = ui.options(depts, v["department"], empty=t(req, "reg.choose_dept"))
    consent_err = f'<em class="ferr" id="e-consent">{esc(errors["consent"])}</em>' if "consent" in errors else ""
    ip_err = f'<em class="ferr" id="e-ip">{esc(errors["ip_consent"])}</em>' if "ip_consent" in errors else ""
    top_html = f'<div class="flash err" role="alert">{esc(top)}</div>' if top else ""
    body = f"""<div class="auth">
  <section class="auth-side">
    <a href="/login{_lang_qs(req)}" class="auth-logo"><span class="plate"><img src="/static/logos/company.png" alt="{esc(company)}" width="120" height="34"></span></a>
    <h1>{esc(t(req, "reg.hero"))}</h1>
    <p>{esc(t(req, "reg.hero_d"))}</p>
    <ol class="steps">{steps}</ol>
    <p class="auth-sec">{ui.icon("shield", 16)} {esc(t(req, "reg.secure_note"))}</p>
  </section>
  <form method="post" class="card auth-form">
    <h2>{esc(t(req, "reg.title"))}</h2>
    <p class="muted">{esc(t(req, "reg.lead"))}</p>
    {top_html}
    <input type="hidden" name="csrf" value="{esc(pre_csrf(req))}">
    <input type="hidden" name="stamp" value="{esc(security.form_stamp())}">
    <input type="hidden" name="lang" value="{esc(req.lang)}">
    <div class="hp" aria-hidden="true"><label>Website <input name="website" tabindex="-1" autocomplete="off"></label></div>
    {fld("full_name", t(req, "user.name"), f'<input name="full_name" required minlength="3" maxlength="100" autocomplete="name" value="{esc(v["full_name"])}"{inv("full_name")}>', t(req, "reg.name_hint"))}
    <div class="g2">
    {fld("email", t(req, "user.email"), f'<input name="email" type="email" required maxlength="254" autocomplete="email" inputmode="email" spellcheck="false" value="{esc(v["email"])}"{inv("email")}>')}
    {fld("phone", t(req, "reg.phone"), f'<input name="phone" type="tel" maxlength="20" autocomplete="tel" inputmode="tel" placeholder="+998 90 123 45 67" value="{esc(v["phone"])}"{inv("phone")}>')}
    </div>
    {fld("department", t(req, "user.primary_dept"), f'<select name="department" required{inv("department")}>{dept_opts}</select>', t(req, "reg.dept_hint"))}
    {fld("password", t(req, "login.password"), f'<div class="pw"><input name="password" type="password" required minlength="10" maxlength="128" autocomplete="new-password" data-pwmeter="pwm"{inv("password")}><button type="button" class="pw-eye" data-pwtoggle aria-label="{esc(t(req, "reg.show_pw"))}">👁</button></div><div class="pwm" id="pwm" aria-live="polite"><i></i><span data-l1="{esc(t(req, "reg.pw1"))}" data-l2="{esc(t(req, "reg.pw2"))}" data-l3="{esc(t(req, "reg.pw3"))}"></span></div>', t(req, "me.rules"))}
    {fld("password2", t(req, "me.new2"), f'<input name="password2" type="password" required minlength="10" maxlength="128" autocomplete="new-password"{inv("password2")}>')}
    <label class="chk consent{" bad" if "consent" in errors else ""}"><input type="checkbox" name="consent" value="1" required{" checked" if req.form.get("consent") == "1" else ""}> <span>{esc(t(req, "reg.consent"))}</span></label>
    {consent_err}
    <label class="chk consent{" bad" if "ip_consent" in errors else ""}"><input type="checkbox" name="ip_consent" value="1" required{" checked" if req.form.get("ip_consent") == "1" else ""}> <span>{esc(t(req, "reg.ip_consent"))}</span></label>
    {ip_err}
    <button class="btn wide">{esc(t(req, "reg.submit"))}</button>
    <p class="hint">{esc(t(req, "reg.have_account"))} <a href="/login{_lang_qs(req)}">{esc(t(req, "login.submit"))}</a></p>
    <div class="langs-l">{langs}</div>
  </form>
</div>"""
    return ui.bare(req, t(req, "reg.title"), body, seo={"path": "/register", "description": t(req, "seo.register")})


@route("/register/done", login=False)
def register_done(req):
    if not registration_open():
        raise HTTPError(404)
    lang = req.query.get("lang")
    if lang in LANGS:
        req.lang = lang
    body = f"""<div class="login"><div class="card done">
<div class="done-ic">✓</div>
<h2>{esc(t(req, "reg.done_title"))}</h2>
<p>{esc(t(req, "reg.done_text"))}</p>
<a class="btn wide" href="/login{_lang_qs(req)}">{esc(t(req, "reg.to_login"))}</a></div></div>"""
    return ui.bare(req, t(req, "reg.done_title"), body)


# =====================================================================
#  ARIZALARNI KO'RIB CHIQISH (admin, bo'lim boshlig'i)
# =====================================================================
@route("/signups", methods=("GET", "POST"))
def signups(req):
    u = req.user
    require(perms.can_review_signups(u))
    if req.method == "POST":
        s = db.q1("SELECT * FROM signups WHERE id=?", (req.fi("id"),))
        if not s:
            raise HTTPError(404)
        require(perms.can_review_signup(u, s) and s["status"] == "pending")
        act, note = req.f("action"), req.f("note")[:500]
        if act not in ("approve", "reject"):
            raise HTTPError(400)
        now = db.now()
        before = {"status": "pending"}
        if act == "approve":
            dept = db.q1("SELECT id FROM departments WHERE id=? AND is_active=1", (s["department_id"],)) if s["department_id"] else None
            if not dept:
                raise Redirect(link(req, "/signups?err=reg.err_dept_gone"))
            if db.q1("SELECT 1 FROM users WHERE lower(email)=?", (s["email"].lower(),)):
                raise Redirect(link(req, "/signups?err=user.err_email"))
            data = {"full_name": s["full_name"], "email": s["email"], "phone": s["phone"], "role": "member",
                    "hourly_cost": 0, "lang": s["lang"], "is_active": 1}
            new_id = db.ex("""INSERT INTO users(full_name, email, phone, role, hourly_cost, lang, is_active, password_hash, created_at)
                              VALUES (?,?,?,?,?,?,?,?,?)""", (*data.values(), s["password_hash"], now))
            db.ex("INSERT INTO memberships(user_id, department_id, is_primary, is_head) VALUES (?,?,1,0)", (new_id, dept["id"]))
            db.audit(u["id"], "User", new_id, None, {**data, "primary": dept["id"], "via": f"signup #{s['id']}"})
            db.ex("""UPDATE signups SET status='approved', reviewer_id=?, review_note=?, user_id=?, reviewed_at=?, password_hash=''
                     WHERE id=?""", (u["id"], note, new_id, now, s["id"]))
            db.audit(u["id"], "Signup", s["id"], before, {"status": "approved", "user_id": new_id, "note": note})
            db.notify(new_id, t(s["lang"], "notif.signup_welcome", name=u["full_name"]), "/")
        else:
            db.ex("UPDATE signups SET status='rejected', reviewer_id=?, review_note=?, reviewed_at=?, password_hash='' WHERE id=?",
                  (u["id"], note, now, s["id"]))
            db.audit(u["id"], "Signup", s["id"], before, {"status": "rejected", "note": note})
        raise Redirect(link(req, "/signups?ok=" + ("reg.approved" if act == "approve" else "reg.rejected")))

    sel = """SELECT s.*, d.name dname, d.color dcolor, r.full_name rname FROM signups s
             LEFT JOIN departments d ON d.id=s.department_id LEFT JOIN users r ON r.id=s.reviewer_id"""
    admin = perms.is_admin(u)
    pend = [s for s in db.q(sel + " WHERE s.status='pending' ORDER BY s.id") if perms.can_review_signup(u, s)]
    items = []
    for s in pend:
        dchip = ui.dept_chip({"name": s["dname"], "color": s["dcolor"]}) if s["dname"] else '<span class="muted">—</span>'
        tech = f'<div class="muted small">IP: {esc(s["ip"])} · {esc(s["user_agent"][:80])}</div>' if admin else ""
        items.append(f"""<div class="actbox">
<b>{esc(s["full_name"])}</b> {dchip}
<div class="muted">{esc(s["email"])}{" · " + esc(s["phone"]) if s["phone"] else ""} · {esc(s["created_at"][:16])}</div>{tech}
<form method="post" class="cform">{ui.csrf_input(req)}<input type="hidden" name="id" value="{s["id"]}">
<input name="note" maxlength="500" placeholder="{esc(t(req, "att.note_ph"))}">
<button class="btn sm" name="action" value="approve">{esc(t(req, "att.approve"))}</button>
<button class="btn sm ghost danger" name="action" value="reject">{esc(t(req, "att.reject"))}</button></form></div>""")
    blocks = ui.card(t(req, "reg.pending", n=len(pend)), "".join(items) or ui.empty(req, "reg.no_pending"))
    hist = [s for s in db.q(sel + " WHERE s.status!='pending' ORDER BY s.reviewed_at DESC LIMIT 300") if perms.can_review_signup(u, s)][:40]
    rows = []
    for s in hist:
        cls = "st-done" if s["status"] == "approved" else "st-rejected"
        who = (f'<a href="{esc(link(req, "/users/%d" % s["user_id"]))}">{esc(s["full_name"])}</a>' if s["user_id"] else esc(s["full_name"]))
        rows.append([esc((s["reviewed_at"] or "")[:16]), who, esc(s["email"]),
                     ui.dept_chip({"name": s["dname"], "color": s["dcolor"]}) if s["dname"] else "—",
                     f'<span class="badge {cls}">{esc(t(req, "reg.s." + s["status"]))}</span>',
                     esc(s["rname"] or "") + (f'<br><small class="muted">{esc(s["review_note"])}</small>' if s["review_note"] else "")])
    if rows:
        blocks += ui.card(t(req, "att.history"), ui.table(
            [t(req, "time.date"), t(req, "user.name"), t(req, "user.email"), t(req, "common.department"),
             t(req, "common.status"), t(req, "att.reviewer")], rows))
    state = t(req, "reg.open") if registration_open() else t(req, "reg.closed")
    note = f'<p class="lead">{esc(state)}' + (f' <a href="/register" target="_blank" rel="noopener">/register</a>' if registration_open() else "") + "</p>"
    return ui.layout(req, t(req, "nav.signups"), note + blocks)
