"""MOS 2.0: birinchi kirishdagi onboarding (3 ekran) va "Hafta ustasi" tanlovi.

Onboarding (brief): 1) Tanishuv - MOS ma'nosi, Forobiy iqtibosi, ikki majburiy belgi (qoidalar qabul qilindi -
sana va versiya saqlanadi; Telegram ikki bosqichli paroli yoqildi - xodimning o'zi tasdiqlaydi). 2) Profil - rasm,
rol va bo'limni tasdiqlash. 3) Bosh ekran - telefonga qo'shish. Keyin Bugun (bosh sahifa).
Qoidalar versiyasi (sozlama rules_version) o'zgarsa, faqat 1-ekran qayta so'raladi.
"""
from . import db, files, rituals, ui
from .i18n import t
from .perms import require
from .web import HTTPError, Redirect, esc, route

STEPS = (1, 2, 3)
# Onboarding tugamaguncha ham ochiladigan manzillar
ALLOWED_PREFIXES = ("/onboarding", "/logout", "/welcome", "/static/", "/lang", "/notifications", "/favicon.ico",
                    "/manifest.webmanifest")


def rules_version():
    return db.setting("rules_version", "2.0") or "2.0"


def needs_onboarding(u):
    if u is None:
        return False
    if not u["onboarding_done_at"]:
        return True
    return (u["rules_version"] or "") != rules_version()


def guard(req):
    """web.dispatch dan: onboarding tugamagan bo'lsa boshqa sahifalar ochilmaydi."""
    p = req.path
    if p.startswith(ALLOWED_PREFIXES) or p.startswith("/users/") and p.endswith("/avatar"):
        return
    if needs_onboarding(req.user):
        raise Redirect("/onboarding")


def _stepbar(req, n):
    items = "".join(f'<li class="{"is-on" if i == n else ("is-done" if i < n else "")}"><span>{i}</span>{esc(t(req, f"onb.s{i}"))}</li>'
                    for i in STEPS)
    return f'<ol class="stepbar" aria-label="{esc(t(req, "onb.progress", n=n))}">{items}</ol>'


def _current_step(u):
    if not u["rules_accepted_at"] or (u["rules_version"] or "") != rules_version() or not u["tg_password_confirmed_at"]:
        return 1
    if not u["onboarding_done_at"]:
        return 2 if not db.q1("SELECT 1 FROM audit_log WHERE actor_id=? AND entity='Onboarding' AND after_json LIKE '%profile%'",
                              (u["id"],)) else 3
    return 1


@route("/onboarding")
def onboarding(req):
    if not needs_onboarding(req.user):
        raise Redirect("/")
    raise Redirect(f"/onboarding/{_current_step(req.user)}")


@route(r"/onboarding/(?P<step>[123])", methods=("GET", "POST"))
def onboarding_step(req, step):
    u = req.user
    step = int(step)
    if not needs_onboarding(u) and req.method == "GET":
        raise Redirect("/")
    cur = _current_step(u)
    if step > cur:
        raise Redirect(f"/onboarding/{cur}")
    err = ""
    if req.method == "POST":
        if step == 1:
            if req.form.get("rules") == "1" and req.form.get("tgpass") == "1":
                db.ex("UPDATE users SET rules_accepted_at=?, rules_version=?, tg_password_confirmed_at=? WHERE id=?",
                      (db.now(), rules_version(), db.now(), u["id"]))
                db.audit(u["id"], "Onboarding", u["id"], None, {"step": "rules", "rules_version": rules_version()})
                if u["onboarding_done_at"]:          # faqat qoidalar yangilangan edi
                    raise Redirect("/")
                raise Redirect("/onboarding/2")
            err = t(req, "onb.need_both")
        elif step == 2:
            up = (req.files.get("avatar") or [None])[0]
            if up and up.data:
                info, ferr = files.check(up, True)
                if ferr:
                    err = t(req, ferr)
                else:
                    token = files.save_avatar(up, info, u["avatar"] or "")
                    db.ex("UPDATE users SET avatar=? WHERE id=?", (token, u["id"]))
            if not err:
                db.audit(u["id"], "Onboarding", u["id"], None, {"step": "profile", "photo": bool(up and up.data)})
                raise Redirect("/onboarding/3")
        elif step == 3:
            db.ex("UPDATE users SET onboarding_done_at=? WHERE id=?", (db.now(), u["id"]))
            db.audit(u["id"], "Onboarding", u["id"], None, {"step": "done"})
            raise Redirect("/")
    csrf = ui.csrf_input(req)
    flash = f'<div class="flash err" role="alert">{esc(err)}</div>' if err else ""
    if step == 1:
        q = rituals.line(1)
        rule13 = rituals.line(13)
        rules = "".join(f"<li>{esc(t(req, f'onb.rule{i}'))}</li>" for i in (1, 2, 3, 4))
        body = f"""<h1 class="ac-title">{esc(t(req, "onb.s1_title"))}</h1>
<p class="ac-lead">{esc(t(req, "onb.meaning"))}</p>
<figure class="onb-quote"><blockquote>{esc(rituals.text_of(q, req.lang))}</blockquote><figcaption>{esc(rituals.source_of(q, req.lang))}</figcaption></figure>
<h2 class="onb-h">{esc(t(req, "onb.rules_title", v=rules_version()))}</h2>
<ol class="onb-rules">{rules}</ol>
<p class="onb-small">{esc(rituals.text_of(rule13, req.lang))} <span>({esc(rituals.source_of(rule13, req.lang))})</span></p>
<form method="post" data-require-checks>{csrf}{flash}
<label class="onb-check"><input type="checkbox" name="rules" value="1" required> <span>{esc(t(req, "onb.accept_rules"))}</span></label>
<label class="onb-check"><input type="checkbox" name="tgpass" value="1" required> <span>{esc(t(req, "onb.tg_password"))}</span></label>
<p class="onb-small">{esc(t(req, "onb.tg_password_how"))}</p>
<button class="btn wide" data-needs-checks>{esc(t(req, "onb.continue"))}</button></form>"""
    elif step == 2:
        ms = db.q("""SELECT d.name, m.is_primary, m.is_head FROM memberships m JOIN departments d ON d.id=m.department_id
                     WHERE m.user_id=? ORDER BY m.is_primary DESC""", (u["id"],))
        depts = ", ".join(r["name"] + (f" ({t(req, 'onb.head')})" if r["is_head"] else "") for r in ms) or "-"
        photo = (f'<img class="onb-av" src="/users/{u["id"]}/avatar?v={esc(u["avatar"][:8])}" alt="">' if u["avatar"]
                 else f'<span class="onb-av empty">{esc(u["full_name"][:1])}</span>')
        body = f"""<h1 class="ac-title">{esc(t(req, "onb.s2_title"))}</h1>
<p class="ac-lead">{esc(t(req, "onb.s2_lead"))}</p>
<form method="post" enctype="multipart/form-data">{csrf}{flash}
<div class="onb-photo">{photo}<label class="btn ghost sm">{esc(t(req, "onb.photo"))}<input type="file" name="avatar" accept="image/jpeg,image/png,image/webp" hidden></label></div>
<dl class="approve-meta">
  <div><dt>{esc(t(req, "onb.name"))}</dt><dd>{esc(u["full_name"])}</dd></div>
  <div><dt>{esc(t(req, "onb.role"))}</dt><dd>{esc(ui.role_label(req, u["role"], u))}</dd></div>
  <div><dt>{esc(t(req, "onb.dept"))}</dt><dd>{esc(depts)}</dd></div>
</dl>
<p class="onb-small">{esc(t(req, "onb.wrong_data"))}</p>
<button class="btn wide">{esc(t(req, "onb.confirm"))}</button></form>"""
    else:
        body = f"""<h1 class="ac-title">{esc(t(req, "onb.s3_title"))}</h1>
<p class="ac-lead">{esc(t(req, "onb.s3_lead"))}</p>
<div class="onb-howto">
  <div><h3>iPhone</h3><ol><li>{esc(t(req, "onb.ios1"))}</li><li>{esc(t(req, "onb.ios2"))}</li><li>{esc(t(req, "onb.ios3"))}</li></ol></div>
  <div><h3>Android</h3><ol><li>{esc(t(req, "onb.and1"))}</li><li>{esc(t(req, "onb.and2"))}</li><li>{esc(t(req, "onb.and3"))}</li></ol></div>
</div>
<form method="post">{csrf}<button class="btn wide">{esc(t(req, "onb.go_today"))}</button></form>"""
    return ui.auth_page(req, t(req, f"onb.s{step}_title"), _stepbar(req, step) + body, side=False, wide=True)


# ---------------- Hafta ustasi ----------------
@route("/recognition", methods=("GET", "POST"))
def recognition(req):
    u = req.user
    require(rituals.can_pick(u))
    week = rituals.week_of()
    rec = rituals.recognition(week)
    is_open = rituals.pick_open()
    err = ""
    if req.method == "POST":
        if not is_open:
            raise HTTPError(403)
        pick = db.q1("SELECT * FROM users WHERE id=? AND is_active=1", (req.fi("user_id") or 0,))
        reason = req.f("reason")[:300]
        if not pick or len(reason) < 10:
            err = t(req, "rec.need")
        else:
            dept = db.q1("""SELECT d.name FROM memberships m JOIN departments d ON d.id=m.department_id
                            WHERE m.user_id=? ORDER BY m.is_primary DESC LIMIT 1""", (pick["id"],))
            db.ex("""INSERT INTO recognitions(week, user_id, department, reason, picked_by, created_at) VALUES (?,?,?,?,?,?)
                     ON CONFLICT(week) DO UPDATE SET user_id=excluded.user_id, department=excluded.department,
                     reason=excluded.reason, picked_by=excluded.picked_by, created_at=excluded.created_at""",
                  (week, pick["id"], dept["name"] if dept else "", reason, u["id"], db.now()))
            db.audit(u["id"], "Recognition", pick["id"], {"user_id": rec["user_id"] if rec else None},
                     {"week": week, "user_id": pick["id"], "reason": reason})
            raise Redirect("/recognition?ok=common.saved")
    users = db.q("SELECT id, full_name FROM users WHERE is_active=1 AND role != 'admin' ORDER BY full_name")
    opts = "".join(f'<option value="{x["id"]}"{" selected" if rec and rec["user_id"] == x["id"] else ""}>{esc(x["full_name"])}</option>'
                   for x in users)
    current = (f'<p class="rec-now"><b>{esc(rec["full_name"])}</b>{" · " + esc(rec["department"]) if rec["department"] else ""}'
               f'<br><span>{esc(rec["reason"])}</span></p>' if rec else f'<p class="muted">{esc(t(req, "rec.none"))}</p>')
    form = ""
    if is_open:
        form = f"""<form method="post" class="g2">{ui.csrf_input(req)}
{ui.field(t(req, "rec.person"), f'<select name="user_id" required><option value=""></option>{opts}</select>')}
{ui.field(t(req, "rec.reason"), f'<textarea name="reason" rows="3" maxlength="300" minlength="10" required placeholder="{esc(t(req, "rec.reason_ph"))}">{esc(rec["reason"] if rec else "")}</textarea>')}
<div class="g2-full">{f'<div class="flash err">{esc(err)}</div>' if err else ""}<button class="btn">{esc(t(req, "rec.save"))}</button></div></form>"""
    else:
        form = f'<p class="muted">{esc(t(req, "rec.closed"))}</p>'
    body = ui.card(t(req, "rec.this_week", week=week), current + form, "") + \
        ui.card(t(req, "rec.preview"), f'<pre class="rec-preview">{esc(rituals.friday_text(week))}</pre>')
    return ui.layout(req, t(req, "rec.title"), f'<p class="lead">{esc(t(req, "rec.lead"))}</p>' + body)
