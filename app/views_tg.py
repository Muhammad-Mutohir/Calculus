"""MOS 2.0 kirish oqimi (saytdagi qismi): Telegram'da tasdiqlashni kutish, "Xush kelibsiz", profil va admin bo'limlari.

Holatlar (brief): 1-2 email va kod (hozircha email + parol; keyinchalik Cloudflare Access), 3 - Telegram'da tasdiqlash,
4 - Xush kelibsiz. Parolni tiklash va ro'yxatdan o'tish yo'q: kirish yo'qolsa - COO orqali.
"""
import json
import time

from . import db, devices, perms, rituals, telegram, ui
from .i18n import t
from .perms import require
from .web import HTTPError, Redirect, Response, create_session, destroy_session, esc, route, set_cookie


def safe_next(nxt):
    nxt = nxt or "/"
    return nxt if nxt.startswith("/") and nxt[1:2] not in ("/", "\\") and not nxt.startswith("/login") else "/"


def complete_login(req, u, dev, nxt="/"):
    """Sessiya ochiladi va "Xush kelibsiz" ga o'tiladi (login, tasdiqdan keyin)."""
    for k in (f"e:{u['email'].lower()}", f"ip:{req.ip}"):
        db.ex("DELETE FROM login_attempts WHERE key=?", (k,))
    destroy_session(req)
    create_session(req, u["id"], dev["id"] if dev else None)
    db.audit(u["id"], "Session", u["id"], None, {"event": "login", "ip": req.ip, "device": dev["id"] if dev else None,
                                                  "trusted": bool(dev and devices.is_trusted(dev))})
    from .web import qs
    raise Redirect("/welcome?" + qs(next=safe_next(nxt)))


# ---------------- 3. Telegram'da tasdiqlash ----------------
def _req_of(req):
    return devices.by_ticket(req.cookies.get(devices.REQUEST_COOKIE, ""))


@route("/login/approve", login=False)
def approve_wait(req):
    r = _req_of(req)
    if not r:
        raise Redirect("/login")
    if r["status"] in ("expired", "denied", "rejected", "used"):
        set_cookie(req, devices.REQUEST_COOKIE, "", max_age=0)
        raise Redirect("/login?err=" + {"expired": "auth.expired", "denied": "auth.denied", "rejected": "auth.rejected",
                                        "used": "auth.expired"}[r["status"]])
    if r["status"] == "approved":
        raise Redirect("/login/approve/finish")
    left = max(0, int(devices.REQUEST_TTL - (time.time() - r["created_at"])))
    card = f"""<h1 class="ac-title">{esc(t(req, "auth.tg_title"))}</h1>
<p class="ac-lead">{esc(t(req, "auth.tg_body"))}</p>
<div class="approve-num" aria-label="{esc(t(req, "auth.tg_number"))}"><small>{esc(t(req, "auth.tg_number"))}</small><b>{r["number"]:02d}</b></div>
<dl class="approve-meta">
  <div><dt>{esc(t(req, "auth.device"))}</dt><dd>{esc(r["device_label"] or "-")}</dd></div>
  <div><dt>{esc(t(req, "auth.place"))}</dt><dd>{esc(r["city"] or r["ip"] or "-")}</dd></div>
  <div><dt>{esc(t(req, "auth.status"))}</dt><dd><span class="pulse" aria-hidden="true"></span><span data-approve-state>{esc(t(req, "auth.waiting"))}</span>
    · <span data-approve-left>{left}</span> s</dd></div>
</dl>
<div data-approve-poll="/login/approve/status" data-approve-done="/login/approve/finish" data-approve-fail="/login?err=auth.expired"></div>
<noscript><meta http-equiv="refresh" content="3"></noscript>
<a class="btn ghost wide" href="/login/approve">{esc(t(req, "auth.check"))}</a>
<form method="post" action="/login/approve/cancel" class="ac-back"><button class="linkbtn">← {esc(t(req, "auth.back"))}</button></form>
<p class="ac-note">{esc(t(req, "auth.not_me_note"))}</p>"""
    return ui.auth_page(req, t(req, "auth.tg_title"), card)


@route("/login/approve/status", login=False)
def approve_status(req):
    """Kutish sahifasi har 2 soniyada so'raydi. Faqat holat qaytadi (shaxsiy ma'lumot yo'q)."""
    r = _req_of(req)
    st = r["status"] if r else "expired"
    if st == "used":
        st = "expired"
    left = max(0, int(devices.REQUEST_TTL - (time.time() - r["created_at"]))) if r else 0
    fail = {"expired": "auth.expired", "denied": "auth.denied", "rejected": "auth.rejected"}.get(st, "")
    body = json.dumps({"status": st, "left": left, "fail": "/login?err=" + fail if fail else ""})
    return Response(body, content_type="application/json; charset=utf-8", headers=[("Cache-Control", "no-store")])


@route("/login/approve/finish", login=False)
def approve_finish(req):
    ticket = req.cookies.get(devices.REQUEST_COOKIE, "")
    r = devices.finish(ticket)
    if not r:
        raise Redirect("/login/approve")
    set_cookie(req, devices.REQUEST_COOKIE, "", max_age=0)
    u = db.q1("SELECT * FROM users WHERE id=? AND is_active=1", (r["user_id"],))
    dev = db.q1("SELECT * FROM devices WHERE id=?", (r["device_id"],))
    if not u or not dev:
        raise Redirect("/login")
    complete_login(req, u, dev, r["next_url"])


@route("/login/approve/cancel", methods=("POST",), login=False)
def approve_cancel(req):
    devices.cancel(req.cookies.get(devices.REQUEST_COOKIE, ""))
    set_cookie(req, devices.REQUEST_COOKIE, "", max_age=0)
    raise Redirect("/login")


# ---------------- 4. Xush kelibsiz ----------------
@route("/welcome")
def welcome(req):
    u = req.user
    n, m = rituals.today_counts(u["id"])
    name = u["first_name"] if "first_name" in u.keys() and u["first_name"] else u["full_name"].split(" ")[0]
    nxt = safe_next(req.query.get("next"))
    if not u["onboarding_done_at"]:
        nxt = "/onboarding"
    card = f"""<h1 class="ac-title">{esc(t(req, "auth.welcome", name=name))}</h1>
<p class="ac-lead">{esc(t(req, "auth.welcome_body"))}</p>
<div class="welcome-counts">
  <div><b>{n}</b><span>{esc(t(req, "auth.today_tasks"))}</span></div>
  <div><b>{m}</b><span>{esc(t(req, "auth.today_deadlines"))}</span></div>
</div>
<a class="btn wide" href="{esc(nxt)}" autofocus>{esc(t(req, "auth.start_work"))}</a>"""
    return ui.auth_page(req, t(req, "auth.welcome", name=name), card)


# ---------------- Profil: Telegram ----------------
def profile_card(req):
    """/me sahifasidagi "Telegram" kartasi."""
    u = req.user
    csrf = ui.csrf_input(req)
    if not telegram.enabled():
        return ui.card(t(req, "tg.title"), f'<p class="muted">{esc(t(req, "tg.not_configured"))}</p>')
    if not telegram.is_linked(u["id"]):
        body = (f'<p>{esc(t(req, "tg.not_linked"))}</p>'
                f'<form method="post" action="/me/telegram">{csrf}<button class="btn" name="action" value="link">'
                f'{esc(t(req, "tg.link"))}</button></form>')
        return ui.card(t(req, "tg.title"), body)
    notify = (f'<form method="post" action="/me/telegram" class="tgrow">{csrf}<span>{esc(t(req, "tg.notify"))}: '
              f'<b>{esc(t(req, "tg.on" if u["tg_notify"] else "tg.off"))}</b></span>'
              f'<button class="btn ghost sm" name="action" value="{"notify_off" if u["tg_notify"] else "notify_on"}">'
              f'{esc(t(req, "tg.turn_off" if u["tg_notify"] else "tg.turn_on"))}</button></form>')
    devs = db.q("""SELECT * FROM devices WHERE user_id=? AND revoked_at IS NULL AND approved_at IS NOT NULL
                   ORDER BY last_seen DESC LIMIT 10""", (u["id"],))
    cur = devices.device_for(req, u["id"], create=False)
    cur_id = cur["id"] if cur else None

    def dev_row(d):
        mine = d["id"] == cur_id
        tag = f' <span class="badge soft">{esc(t(req, "tg.this_device"))}</span>' if mine else ""
        confirm = t(req, "tg.kick_self_confirm" if mine else "tg.kick_confirm", name=d["label"] or "-")
        return (f'<li><span><b>{esc(d["label"] or "-")}</b>{tag}</span><span class="tgdev-r"><small>{esc((d["last_seen"] or "")[:16])}'
                f'{" · " + esc(t(req, "tg.trusted")) if (d["trusted_until"] or 0) > time.time() else ""}</small>'
                f'<form method="post" action="/me/telegram" data-confirm="{esc(confirm)}">{csrf}'
                f'<input type="hidden" name="device" value="{int(d["id"])}">'
                f'<button class="btn ghost sm danger" name="action" value="kick">{esc(t(req, "tg.kick"))}</button></form></span></li>')
    rows = "".join(dev_row(d) for d in devs)
    devices_html = (f'<div class="tgdev"><p class="tgdev-h">{esc(t(req, "tg.devices"))}</p><ul>{rows}</ul></div>' if rows else "")
    body = (f'<p class="tgok">{esc(t(req, "tg.linked", date=(u["tg_linked_at"] or "")[:10]))}</p>'
            f'{notify}{devices_html}<p class="hint">{esc(t(req, "tg.lost_phone"))}</p>')
    return ui.card(t(req, "tg.title"), body)


@route("/me/telegram", methods=("POST",))
def me_telegram(req):
    u = req.user
    action = req.f("action")
    if action == "link":
        url = telegram.create_link(u["id"])
        if not url:
            raise Redirect("/me?err=tg.bot_unreachable")
        db.audit(u["id"], "Telegram", u["id"], None, {"event": "link_requested"})
        return _link_page(req, url, t(req, "tg.link_expires"), "/me")
    if not telegram.is_linked(u["id"]):
        raise Redirect("/me")
    if action == "kick":
        # Faqat O'Z qurilmasi: boshqa xodimning qurilma raqami yuborilsa - topilmadi
        d = db.q1("SELECT * FROM devices WHERE id=? AND user_id=? AND revoked_at IS NULL", (req.fi("device") or 0, u["id"]))
        if not d:
            raise HTTPError(404)
        db.ex("UPDATE devices SET revoked_at=?, trusted_until=0 WHERE id=?", (db.now(), d["id"]))
        db.ex("DELETE FROM sessions WHERE user_id=? AND device_id=?", (u["id"], d["id"]))
        db.audit(u["id"], "Device", d["id"], {"label": d["label"]}, {"event": "device_revoked"})
        if req.session and req.session["device_id"] == d["id"]:
            raise Redirect("/login")                    # o'zini chiqardi
        raise Redirect("/me?ok=common.saved")
    if action in ("notify_on", "notify_off"):
        db.ex("UPDATE users SET tg_notify=? WHERE id=?", (1 if action == "notify_on" else 0, u["id"]))
        raise Redirect("/me?ok=common.saved")
    raise HTTPError(400)


def _link_page(req, url, note, back):
    """Forma javobida t.me ga yo'naltirib bo'lmaydi (CSP form-action 'self') - havola sahifada ko'rsatiladi."""
    body = ui.card(t(req, "tg.link"), f"""<div class="tglink">
<p>{esc(t(req, "tg.link_step"))}</p>
<a class="btn" href="{esc(url)}" target="_blank" rel="noopener noreferrer">{esc(t(req, "tg.open_bot"))}</a>
<p class="tglink-url"><code>{esc(url)}</code></p>
<p class="hint">{esc(note)}</p>
<p><a href="{esc(back)}">← {esc(t(req, "auth.back"))}</a></p></div>""")
    resp = Response(ui.layout(req, t(req, "tg.link"), body))
    resp.headers.append(("Cache-Control", "no-store"))
    return resp


# ---------------- Admin: xodimning Telegram'i va qurilmalari ----------------
def admin_block(req, target):
    """Xodim kartasida (admin uchun): Telegram holati, taklif havolasi, uzish, hamma joydan chiqarish.
    Qaytaradi: (tugmalar, formalar). Tugmalar tahrirlash formasi ICHIDA turadi, lekin form="..." orqali
    alohida formalarga bog'langan; formalarning o'zi asosiy formadan TASHQARIDA chiziladi
    (ichma-ich form brauzerda asosiy formani buzadi va "Saqlash" ishlamay qoladi)."""
    if not target or not target.get("id"):
        return "", ""
    linked = bool(target.get("tg_linked_at")) and bool(target.get("telegram_chat_id"))
    state = t(req, "tg.linked", date=(target.get("tg_linked_at") or "")[:10]) if linked else t(req, "tg.not_linked_short")
    csrf = ui.csrf_input(req)
    uid = int(target["id"])

    def frm(name, confirm=""):
        dc = f' data-confirm="{esc(confirm)}"' if confirm else ""
        return f'<form method="post" action="/users/{uid}/telegram" id="tgf-{name}" hidden{dc}>{csrf}<input type="hidden" name="action" value="{name}"></form>'

    btns = f'<button class="btn sm" form="tgf-invite">{esc(t(req, "tg.invite"))}</button>'
    forms = frm("invite")
    if linked:
        btns += f' <button class="btn ghost sm danger" form="tgf-unlink">{esc(t(req, "tg.unlink"))}</button>'
        forms += frm("unlink", t(req, "tg.unlink_confirm"))
    btns += f' <button class="btn ghost sm danger" form="tgf-logout_all">{esc(t(req, "tg.logout_all"))}</button>'
    forms += frm("logout_all", t(req, "tg.logout_all_confirm"))
    return f'<div class="tgadmin"><b>Telegram:</b> {esc(state)} {btns}</div>', forms


@route(r"/users/(?P<uid>\d+)/telegram", methods=("POST",))
def admin_telegram(req, uid):
    target = db.q1("SELECT * FROM users WHERE id=?", (int(uid),))
    if not target:
        raise HTTPError(404)
    require(perms.can_edit_user(req.user, target))
    action = req.f("action")
    back = f"/users/{int(uid)}/edit"
    if action == "invite":
        url = telegram.create_link(target["id"], telegram.INVITE_TTL)
        if not url:
            raise Redirect(back + "?err=tg.bot_unreachable")
        db.audit(req.user["id"], "Telegram", target["id"], None, {"event": "invite_created"})
        return _link_page(req, url, t(req, "tg.invite_note", name=target["full_name"]), back)
    if action == "unlink":
        telegram.unlink(target["id"], by_user_id=req.user["id"])
        devices.revoke_user(target["id"], req.user["id"])
    elif action == "logout_all":
        devices.revoke_user(target["id"], req.user["id"])
    else:
        raise HTTPError(400)
    raise Redirect(back + "?ok=common.saved")

