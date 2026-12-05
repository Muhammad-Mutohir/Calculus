"""Kirish, bosh sahifa, bildirishnomalar, bo'limlar, xodimlar."""
import os
import re
import time

from . import perms_v2 as P2
from . import db, devices, files, perms, security, ui, views_tg
from .i18n import LANGS, t
from .perms import require
from .security import password_problem
from .views_register import registration_open
from .web import (HTTPError, Redirect, Response, check_password, check_pre_csrf, create_session, dept_url, destroy_session,
                  esc, hash_password, hours, link, money, pre_csrf, qs, route, safe_int, safe_url, valid_date)


def error_page(req, status, message=""):
    key = {403: "err.403", 404: "err.404", 405: "err.404", 413: "err.413"}.get(status, "err.500")
    body = f'<div class="card errbox"><h2>{status}</h2><p>{esc(t(req, key))}</p>'
    if status == 403 and req.user:
        mine = db.q("""SELECT d.* FROM memberships m JOIN departments d ON d.id=m.department_id WHERE m.user_id=?""",
                    (req.user["id"],))
        if mine:
            body += f'<p>{esc(t(req, "err.your_depts"))}</p><div class="sw">' + "".join(
                f'<a href="{esc(dept_url(req, d))}">{ui.dept_chip(d)}</a>' for d in mine) + "</div>"
    body += f'<p><a class="btn" href="/">{esc(t(req, "nav.dashboard"))}</a></p></div>'
    if req.user and req.session:
        req.dept_ctx = None
        return Response(ui.layout(req, t(req, "err.title"), body), status)
    return Response(ui.bare(req, t(req, "err.title"), f'<div class="login">{body}</div>'), status)


# ---------------- Kirish ----------------
MAX_FAILS = 5          # shuncha noto'g'ri urinishdan keyin
LOCK_SECONDS = 15 * 60  # 15 daqiqaga bloklanadi
_DUMMY_HASH = hash_password("timing-equaliser")


def _attempt_keys(req, email):
    return [f"e:{email}", f"ip:{req.ip}"]


def _locked(keys):
    now = time.time()
    for k in keys:
        r = db.q1("SELECT * FROM login_attempts WHERE key=?", (k,))
        if r and r["locked_until"] > now:
            return int((r["locked_until"] - now) // 60) + 1
    return 0


def _register_fail(keys):
    now = time.time()
    for k in keys:
        limit = MAX_FAILS if k.startswith("e:") else MAX_FAILS * 4
        r = db.q1("SELECT * FROM login_attempts WHERE key=?", (k,))
        if not r or now - r["first_at"] > LOCK_SECONDS:
            db.ex("INSERT OR REPLACE INTO login_attempts(key, fails, first_at, locked_until) VALUES (?,?,?,0)", (k, 1, now))
        else:
            fails = r["fails"] + 1
            db.ex("UPDATE login_attempts SET fails=?, locked_until=? WHERE key=?",
                  (fails, now + LOCK_SECONDS if fails >= limit else 0, k))


_LOGIN_NOTICES = {"err": ("auth.expired", "auth.denied", "auth.rejected")}


def _login_notice(req):
    """Telegram tasdig'idan qaytganda (muddati tugadi, rad etildi) - faqat ruxsat etilgan matnlar."""
    out = ""
    for kind, keys in _LOGIN_NOTICES.items():
        k = req.query.get(kind)
        if k in keys and req.method == "GET":
            out += f'<div class="flash {kind}" role="alert">{esc(t(req, k))}</div>'
    return out


@route("/login", methods=("GET", "POST"), login=False)
def login(req):
    """1-holat: email + parol (keyinchalik Cloudflare Access email kodi bilan almashtiriladi).
    Parol to'g'ri bo'lsa: ishonchli qurilma - darhol kiradi, yangi qurilma - Telegram'da tasdiqlash (devices.py)."""
    if req.user and req.method == "GET":
        raise Redirect("/")
    err = ""
    email = ""
    nxt = views_tg.safe_next(req.query.get("next") or req.form.get("next") or "/")
    if req.method == "POST":
        email = req.f("email").lower()[:200]
        keys = _attempt_keys(req, email)
        mins = _locked(keys)
        if not check_pre_csrf(req):
            err = t(req, "login.expired")
        elif mins:
            err = t(req, "login.locked", min=mins)
        else:
            u = db.q1("SELECT * FROM users WHERE lower(email)=? AND is_active=1", (email,))
            ok = check_password(req.form.get("password", ""), u["password_hash"] if u else _DUMMY_HASH)
            if u and ok:
                need = devices.needs_approval(u)
                if need == "blocked":
                    db.audit(u["id"], "Session", u["id"], None, {"event": "login_blocked_no_telegram", "ip": req.ip})
                    err = t(req, "auth.tg_required")
                else:
                    dev = devices.device_for(req, u["id"])
                    if not need or devices.is_trusted(dev):
                        views_tg.complete_login(req, u, dev, nxt)
                    if security.hit_limit(f"lr:{u['id']}", 6, 15 * 60):
                        err = t(req, "login.locked", min=15)
                    else:
                        devices.start_request(req, u, dev, nxt)
                        raise Redirect("/login/approve")
            else:
                _register_fail(keys)
                db.audit(u["id"] if u else None, "Session", u["id"] if u else None, None,
                         {"event": "login_failed", "email": email, "ip": req.ip})
                err = t(req, "login.bad")
    pre = pre_csrf(req)
    lang = req.query.get("lang")
    if lang in LANGS:
        req.lang = lang
    flash = (f'<div class="flash err" role="alert">{esc(err)}</div>' if err else "") + _login_notice(req)
    card = f"""<form method="post" action="/login" novalidate>
    <h1 class="ac-title">{esc(t(req, "login.title"))}</h1>
    <p class="ac-lead">{esc(t(req, "auth.login_body"))}</p>
    {flash}
    <input type="hidden" name="next" value="{esc(nxt)}">
    <input type="hidden" name="csrf" value="{esc(pre)}">
    {ui.field(t(req, "auth.work_email"), f'<input id="em" name="email" type="email" autocomplete="username" required autofocus value="{esc(email)}">')}
    {ui.field(t(req, "login.password"), '<input id="pw" name="password" type="password" autocomplete="current-password" required>')}
    <button class="btn wide">{esc(t(req, "login.submit"))}</button>
  </form>"""
    return ui.auth_page(req, t(req, "login.title"), card)


@route("/logout", methods=("POST",))
def logout(req):
    destroy_session(req)
    raise Redirect("/login")


@route("/lang", methods=("POST",))
def set_lang(req):
    lang = req.f("lang")
    if lang in LANGS:
        db.ex("UPDATE users SET lang=? WHERE id=?", (lang, req.user["id"]))
    nxt = req.f("next") or "/"
    raise Redirect(link(req, nxt if nxt.startswith("/") and nxt[1:2] not in ("/", "\\") else "/"))


# ---------------- Bosh sahifa ----------------
def _my_task_rows(req, where, args, limit=8):
    rows = db.q(f"""SELECT t.*, d.name dname, d.color, v.name vname FROM tasks t JOIN departments d ON d.id=t.department_id
                   LEFT JOIN ventures v ON v.id=t.venture_id WHERE ({where}) AND t.archived_at IS NULL ORDER BY
                   CASE t.status WHEN 'in_progress' THEN 0 WHEN 'todo' THEN 1 WHEN 'review' THEN 2 ELSE 3 END,
                   COALESCE(t.due_date,'9999') LIMIT {limit}""", args)
    return ui.table(
        [t(req, "task.title"), t(req, "common.department"), t(req, "common.status"), t(req, "common.due")],
        [[f'<a href="{esc(link(req, "/tasks/%d" % r["id"]))}">{esc(r["title"])}</a>' +
          (f'<small class="sub">{esc(r["vname"])}</small>' if r["vname"] else ""),
          ui.dept_chip({"name": r["dname"], "color": r["color"]}),
          ui.status_badge(req, "task", r["status"]), ui.due(req, r["due_date"], r["status"] == "done")] for r in rows]) or ui.empty(req)


def _req_rows(req, rows):
    return ui.table(
        [t(req, "req.number"), t(req, "req.title"), t(req, "req.route"), t(req, "common.status")],
        [[f'<code>{esc(r["number"])}</code>', f'<a href="{esc(link(req, "/requests/%d" % r["id"]))}">{esc(r["title"])}</a>',
          f'{ui.dept_chip_by_id(r["from_department_id"])} → {ui.dept_chip_by_id(r["to_department_id"])}',
          ui.status_badge(req, "req", r["status"])] for r in rows]) or ui.empty(req)


def _dept_systems(req, u):
    """Bo'limlarim va ularning tizimlari - bitta blok: har bir bo'lim uchun bitta karta (logo, manzil, rol, tizim va "Ochish")."""
    from .views_apps import visible_apps
    if perms.sees_all(u):
        depts = db.q("SELECT d.*, 0 is_primary, 0 is_head FROM departments d WHERE is_active=1 AND (is_hidden=0 OR ?) ORDER BY name",
                     (1 if perms.is_admin(u) else 0,))
    else:
        depts = db.q("""SELECT d.*, m.is_primary, m.is_head FROM memberships m JOIN departments d ON d.id=m.department_id
                        WHERE m.user_id=? AND d.is_active=1 ORDER BY m.is_primary DESC, d.name""", (u["id"],))
    if not depts:
        return ui.empty(req, "dash.no_departments")
    from . import dept_cards
    depts = sorted(depts, key=dept_cards.sort_key)      # Messenger'dagidek ketma-ketlik
    apps = {}
    for a in visible_apps(u):
        apps.setdefault(a["department_id"], []).append(a)
    base = db.setting("base_domain", "localhost")
    cards = []
    for d in depts:
        roles = "".join(f'<span class="badge {cls}">{esc(t(req, key))}</span>'
                        for cls, key, on in (("st-active", "dept.head", d["is_head"]), ("soft", "dept.primary", d["is_primary"])) if on)
        systems = []
        for a in apps.get(d["id"], []):
            external = a["migration_status"] != "internal"
            target = ' target="_blank" rel="noopener"' if external else ""
            kind = t(req, "dash.sys_external") if external else t(req, "dash.sys_internal")
            sso = f' · {esc(t(req, "apps.sso_on"))}' if external and a["sso_enabled"] else ""
            systems.append(f'<div class="ds-sys"><div><b>{esc(a["name"])}</b><small>{esc(kind)}{sso}</small></div>'
                           f'<a class="btn sm"{target} href="{esc(link(req, "/apps/%d/open" % a["id"]))}">{esc(t(req, "apps.open"))}{" ↗" if external else ""}</a></div>')
        if not systems:
            systems.append(f'<div class="ds-sys"><div><small class="muted">{esc(t(req, "dash.no_system"))}</small></div>'
                           f'<a class="btn sm ghost" href="{esc(dept_url(req, d))}">{esc(t(req, "dash.dept_page"))}</a></div>')
        cards.append(f'<article class="ds" style="--c:{esc(d["color"])}">'
                     f'<a class="ds-head" href="{esc(dept_url(req, d))}"><span class="ds-logo"{_logo_box(d["code"])}>{ui.logo_img(d["logo"], d["name"], d["name"])}</span>'
                     f'<span class="ds-meta"><b>{esc(d["name"])}</b><small>{esc(d["subdomain"])}.{esc(base)}</small></span>{roles}</a>'
                     f'{"".join(systems)}</article>')
    return f'<div class="ds-grid">{"".join(cards)}</div>'


def _upcoming(req, u):
    """Yaqin 7 kundagi kalendar belgilari (bugun ham)."""
    from datetime import date, timedelta
    from .views_calendar import _events, _kind_badge, ev_href, ev_time
    start = db.today()
    end = (date.fromisoformat(start) + timedelta(days=7)).isoformat()
    evs = _events(u, start, end, deadlines=False)      # vazifalar bosh sahifada alohida ko'rinadi
    rows = [[f'<span class="due{" today" if d == start else ""}">{esc(t(req, "cal.today") if d == start else d)}</span>',
             f'<a href="{esc(ev_href(req, e))}">{esc(e["title"])}</a>'
             + (f' <small class="ev-time">{esc(ev_time(e))}</small>' if ev_time(e) else ""), _kind_badge(req, e["kind"])]
            for d, e, _tg in evs[:8]]
    return len(evs), ui.table([t(req, "cal.date"), t(req, "cal.title"), t(req, "cal.kind")], rows) or ui.empty(req, "dash.no_events")


def _revenue_strip(req, u):
    """v2: Bosh sahifada avval pul. Kengash/Asoschi - kompaniya daromadi va kutilayotgan tasdiqlar;
    savdo xodimi - o'z bitimlari; boshqalar - hech narsa."""
    from . import approvals, money as M, perms_v2 as P
    month = M.month_of()
    if P.can_view_council(u):
        rev, target = M.revenue(month), M.target_sum()
        pct = round(rev / target * 100) if target else 0
        mine = approvals.pending_for(u)
        tiles = (f'<a class="ctile" href="{esc(link(req, "/council"))}"><small>{esc(t(req, "council.revenue"))}</small><b>{money(rev)}</b>'
                 f'<div class="bar"><i style="width:{min(pct, 100)}%"></i></div><span>{pct}% · {esc(t(req, "council.target"))}</span></a>'
                 f'<a class="ctile" href="{esc(link(req, "/retainers"))}"><small>{esc(t(req, "council.active_retainers"))}</small>'
                 f'<b>{db.q1("SELECT COUNT(*) c FROM retainers WHERE status=?", ("active",))["c"]}</b><span>MRR {money(M.mrr())}</span></a>'
                 f'<a class="ctile {"warn" if mine else ""}" href="{esc(link(req, "/money/approvals"))}"><small>{esc(t(req, "dash.my_approvals"))}</small>'
                 f'<b>{len(mine)}</b><span>{esc(t(req, "appr.routing_short"))}</span></a>')
        return f'<div class="ctiles home">{tiles}</div>'
    if P.can_view_sales(u) and P.sales_scope(u) == "own":
        deals = db.q("SELECT * FROM deals WHERE owner_id=?", (u["id"],))
        open_v = sum(d["value"] for d in deals if d["stage"] not in ("won", "lost"))
        won = sum(d["value"] for d in deals if d["stage"] == "won" and (d["close_date"] or "")[:7] == month)
        leads_n = db.q1("SELECT COUNT(*) c FROM leads WHERE owner_id=? AND stage IN ('new','contacted','qualified')", (u["id"],))["c"]
        if deals or leads_n:
            return (f'<div class="ctiles home"><a class="ctile" href="{esc(link(req, "/sales"))}"><small>{esc(t(req, "sales.open_value"))}</small>'
                    f'<b>{money(open_v)}</b></a><a class="ctile" href="{esc(link(req, "/sales"))}"><small>{esc(t(req, "sales.won_month"))}</small>'
                    f'<b>{money(won)}</b></a><a class="ctile" href="{esc(link(req, "/sales/leads"))}"><small>{esc(t(req, "sales.tab.leads"))}</small>'
                    f'<b>{leads_n}</b></a></div>')
    return ""


@route("/")
def dashboard(req):
    u = req.user
    ctx = req.dept_ctx
    if ctx is not None:
        require(perms.can_view_department(u, ctx["id"]))
        return department_detail(req, str(ctx["id"]), from_dash=True)
    today = db.today()
    # Bo'limga a'zo bo'lmagan rahbar (CEO/admin) vazifa oluvchi emas, beruvchi: unga "men bergan" vazifalar ko'rsatiladi
    giver = perms.gives_tasks(u) and not perms.member_dept_ids(u)
    if giver:
        open_tasks = db.q1("SELECT COUNT(*) c FROM tasks WHERE creator_id=? AND COALESCE(assignee_id,0)!=? AND status!='done' AND archived_at IS NULL",
                           (u["id"], u["id"]))["c"]
    else:
        open_tasks = db.q1("SELECT COUNT(*) c FROM tasks WHERE assignee_id=? AND status!='done' AND archived_at IS NULL", (u["id"],))["c"]
    heads = perms.inbox_dept_ids(u)
    hl = ",".join(str(i) for i in heads) or "0"
    to_handle = db.q1(f"SELECT COUNT(*) c FROM requests WHERE status='new' AND to_department_id IN ({hl})")["c"]
    assigned = db.q1("SELECT COUNT(*) c FROM requests WHERE assignee_id=? AND status IN ('accepted','in_progress')",
                     (u["id"],))["c"]
    overdue = db.q1("""SELECT (SELECT COUNT(*) FROM tasks WHERE assignee_id=? AND status!='done' AND archived_at IS NULL AND due_date < ?) +
                              (SELECT COUNT(*) FROM requests WHERE assignee_id=? AND status IN ('accepted','in_progress') AND due_date < ?) c""",
                    (u["id"], today, u["id"], today))["c"]
    n_events, events_tbl = _upcoming(req, u)

    def stat(label, value, href, warn=False):
        v = f'<span class="late-n">{value}</span>' if warn else value
        return f'<a class="stat-link" href="{esc(link(req, href))}">{ui.stat(label, v)}</a>'
    stats = [stat(t(req, "dash.given_open" if giver else "dash.my_open_tasks"), open_tasks, "/tasks/all?given=1" if giver else "/tasks/all?mine=1")]
    if overdue:
        stats.append(stat(t(req, "dash.overdue"), overdue, "/tasks/all?mine=1", True))
    stats.append(stat(t(req, "dash.upcoming_n"), n_events, "/calendar"))
    if heads or perms.is_admin(u):
        stats.append(stat(t(req, "dash.incoming_new"), to_handle, "/requests?box=in"))
    stats.append(stat(t(req, "dash.assigned_to_me"), assigned, "/requests"))
    if perms.sees_all(u):
        open_req = db.q1("SELECT COUNT(*) c FROM requests WHERE status NOT IN ('closed','rejected','cancelled')")["c"]
        stats.append(stat(t(req, "dash.open_requests"), open_req, "/requests"))
    blocks = [_today_block(req, u, to_handle, overdue, assigned), _revenue_strip(req, u), f'<div class="stats">{"".join(stats)}</div>']

    # Chap: harakat talab qiladiganlar, vazifalar, yaqin kunlar. O'ng: bo'limlar va tizimlari, yuborgan arizalarim
    need = db.q(f"""SELECT * FROM requests WHERE (status='new' AND to_department_id IN ({hl}))
                    OR (assignee_id=? AND status IN ('accepted','in_progress'))
                    OR (requester_id=? AND status='done') ORDER BY created_at DESC LIMIT 8""", (u["id"], u["id"]))
    new_btn = f'<a class="btn sm" href="{esc(link(req, "/requests/new"))}">+ {esc(t(req, "req.new"))}</a>'
    left = ui.card(t(req, "dash.needs_action"), _req_rows(req, need), new_btn)
    task_rows = (_my_task_rows(req, "t.creator_id=? AND COALESCE(t.assignee_id,0)!=? AND t.status!='done'", (u["id"], u["id"])) if giver
                 else _my_task_rows(req, "t.assignee_id=? AND t.status!='done'", (u["id"],)))
    left += ui.card(t(req, "dash.given_tasks" if giver else "dash.my_tasks"), task_rows,
                    f'<a class="btn sm ghost" href="{esc(link(req, "/tasks/my"))}">{esc(t(req, "common.all"))}</a>')
    left += ui.card(t(req, "dash.upcoming"), events_tbl,
                    f'<a class="btn sm ghost" href="{esc(link(req, "/calendar"))}">{esc(t(req, "nav.calendar"))}</a>')
    right = ui.card(t(req, "dash.depts_systems"), _dept_systems(req, u),
                    f'<a class="btn sm ghost" href="/apps">{esc(t(req, "common.all"))}</a>')
    mine = db.q("SELECT * FROM requests WHERE requester_id=? ORDER BY created_at DESC LIMIT 6", (u["id"],))
    right += ui.card(t(req, "dash.my_requests"), _req_rows(req, mine))
    blocks.append(f'<div class="cols dash">{"<div>" + left + "</div>"}{"<div>" + right + "</div>"}</div>')
    title = t(req, "dash.hello", name=u["full_name"].split()[0])
    return ui.layout(req, title, "".join(blocks))


def _today_block(req, u, to_handle, overdue, assigned=0):
    """"Bugun": xodim kirishi bilan nima qilishi kerakligini ko'radi. Har bir qator - bosiladigan havola."""
    from .views_work import my_inbox
    g = my_inbox(u)
    today = db.today()
    ev = sum(1 for e in db.q("SELECT * FROM calendar_events WHERE event_date=?", (today,)) if perms.can_view_event(u, e))
    done_req = db.q1("SELECT COUNT(*) c FROM requests WHERE requester_id=? AND status='done'", (u["id"],))["c"]
    unread = perms.feedback_unread(u) if perms.receives_feedback(u) else 0
    items = [
        ("🔍", "today.review", len(g["review"]), "/tasks/my", "warn"),
        ("↩", "today.fix", len(g["fix"]), "/tasks/my", "bad"),
        ("⏰", "today.overdue", overdue, "/tasks/my", "bad"),
        ("📥", "today.new", len(g["new"]), "/tasks/my", ""),
        ("📨", "today.requests_in", to_handle, "/requests?box=in", "warn"),
        ("🛠", "today.requests_mine", assigned, "/requests", ""),
        ("✅", "today.requests_done", done_req, "/requests", ""),
        ("💬", "today.unread", unread, "/messenger/inbox", ""),
        ("▶", "today.doing", len(g["doing"]), "/tasks/my", "calm"),
        ("📅", "today.events", ev, "/calendar?view=week", "calm"),
    ]
    rows = "".join(
        f'<a class="td-row {cls}" href="{esc(link(req, href))}"><span class="td-ic">{ic}</span>'
        f'<span class="td-txt">{esc(t(req, key, n=n))}</span><span class="td-go">→</span></a>'
        for ic, key, n, href, cls in items if n)
    if not rows:
        rows = f'<div class="td-ok">✨ {esc(t(req, "today.all_clear"))}</div>'
    return f'<section class="today"><h2>{esc(t(req, "today.title"))}</h2><div class="td-list">{rows}</div></section>'


# ---------------- Bildirishnomalar ----------------
@route("/notifications", methods=("GET", "POST"))
def notifications(req):
    if req.method == "POST":
        db.ex("UPDATE notifications SET is_read=1 WHERE user_id=?", (req.user["id"],))
        raise Redirect(link(req, "/notifications"))
    rows = db.q("SELECT * FROM notifications WHERE user_id=? ORDER BY id DESC LIMIT 100", (req.user["id"],))
    items = "".join(
        f'<a class="notif {"unread" if not r["is_read"] else ""}" href="{esc(link(req, "/notifications/%d" % r["id"]))}">'
        f'<span>{esc(r["text"])}</span><small>{esc(r["created_at"][:16])}</small></a>' for r in rows)
    act = f'<form method="post">{ui.csrf_input(req)}<button class="btn ghost sm">{esc(t(req, "notif.mark_all"))}</button></form>'
    return ui.layout(req, t(req, "nav.notifications"), ui.card("", items or ui.empty(req)), act)


@route(r"/notifications/(?P<nid>\d+)")
def notification_open(req, nid):
    n = db.q1("SELECT * FROM notifications WHERE id=? AND user_id=?", (int(nid), req.user["id"]))
    if not n:
        raise HTTPError(404)
    db.ex("UPDATE notifications SET is_read=1 WHERE id=?", (n["id"],))
    target = n["link"] or "/"
    # Faqat ichki havola: "//evil.com" va "/\evil.com" (brauzer uni "//" deb tushunadi) rad etiladi
    if not target.startswith("/") or target[1:2] in ("/", "\\"):
        target = "/"
    raise Redirect(link(req, target))


# ---------------- Mening profilim ----------------
@route("/me", methods=("GET", "POST"))
def my_profile(req):
    u = req.user
    err = ""
    if req.method == "POST" and req.f("action") == "logout_others":
        # Boshqa barcha qurilmalardan chiqish (joriy sessiya qoladi)
        db.ex("DELETE FROM sessions WHERE user_id=? AND token!=?", (u["id"], req.session["token"]))
        db.audit(u["id"], "Session", u["id"], None, {"event": "logout_others"})
        raise Redirect("/me?ok=me.logged_out_others")
    if req.method == "POST" and req.f("action") in ("avatar", "remove_avatar"):
        # O'z profil rasmini almashtirish / olib tashlash
        if req.f("action") == "remove_avatar":
            files.remove_file(u["avatar"])
            db.ex("UPDATE users SET avatar='' WHERE id=?", (u["id"],))
            raise Redirect("/me?ok=me.avatar_removed")
        up = (req.files.get("avatar") or [None])[0]
        info, aerr = files.check(up, True) if up else (None, "file.err_empty")
        if not aerr:
            db.ex("UPDATE users SET avatar=? WHERE id=?", (files.save_avatar(up, info, u["avatar"]), u["id"]))
            db.audit(u["id"], "User", u["id"], None, {"event": "avatar_changed"})
            raise Redirect("/me?ok=me.avatar_saved")
        err_av = t(req, aerr)
    else:
        err_av = ""
    if req.method == "POST" and req.f("action") not in ("avatar", "remove_avatar"):
        cur, new, new2 = req.form.get("current", ""), req.form.get("new", ""), req.form.get("new2", "")
        pw_key = f"pwchange:{u['id']}"
        if security.is_blocked(pw_key):
            # Sessiya o'g'irlangan bo'lsa ham joriy parolni taxmin qilib bo'lmasin
            err = t(req, "login.locked", min=15)
        elif not check_password(cur, u["password_hash"]):
            security.hit_limit(pw_key, 4, 15 * 60)  # 5-xato urinishdan keyin 15 daqiqa blok
            err = t(req, "me.err_current")
        elif password_problem(new, u["email"], u["full_name"]):
            err = t(req, password_problem(new, u["email"], u["full_name"]))
        elif check_password(new, u["password_hash"]):
            err = t(req, "pw.err_same")
        elif new != new2:
            err = t(req, "me.err_match")
        else:
            db.ex("UPDATE users SET password_hash=? WHERE id=?", (hash_password(new), u["id"]))
            # boshqa barcha qurilmalardagi sessiyalar yopiladi, joriysi qoladi
            db.ex("DELETE FROM sessions WHERE user_id=? AND token!=?", (u["id"], req.session["token"]))
            db.audit(u["id"], "User", u["id"], None, {"event": "password_changed"})
            raise Redirect("/me?ok=me.changed")
    ms = db.q("""SELECT d.*, m.is_primary, m.is_head FROM memberships m JOIN departments d ON d.id=m.department_id
                 WHERE m.user_id=? ORDER BY m.is_primary DESC""", (u["id"],))
    info = [[esc(t(req, "user.email")), esc(u["email"])], [esc(t(req, "user.role")), esc(ui.role_label(req, u["role"], u))],
            [esc(t(req, "nav.departments")), " ".join(ui.dept_chip(m) for m in ms) or "—"],
            [esc(t(req, "user.hourly_cost")), money(u["monthly_salary"]) if u["salary_paid"] else esc(t(req, "user.no_salary"))]]
    sessions = db.q1("SELECT COUNT(*) c FROM sessions WHERE user_id=? AND expires_at > ?", (u["id"], db.now()))["c"]
    form = f"""<form method="post" class="form">{ui.csrf_input(req)}
{f'<div class="flash err">{esc(err)}</div>' if err else ''}
{ui.field(t(req, "me.current"), '<input type="password" name="current" required autocomplete="current-password">')}
{ui.field(t(req, "me.new"), '<input type="password" name="new" required minlength="10" autocomplete="new-password">', t(req, "me.rules"))}
{ui.field(t(req, "me.new2"), '<input type="password" name="new2" required minlength="10" autocomplete="new-password">')}
<button class="btn">{esc(t(req, "me.change"))}</button></form>"""
    csrf = ui.csrf_input(req)
    rm = (f'<form method="post">{csrf}<button class="btn ghost danger sm" name="action" value="remove_avatar">'
          f'{esc(t(req, "me.avatar_remove"))}</button></form>') if u["avatar"] else ""
    av_card = ui.card(t(req, "me.avatar"),
        (f'<div class="flash err">{esc(err_av)}</div>' if err_av else "")
        + f'<div class="me-av">{_avatar(req, u, None, "xl")}<div class="me-av-f">'
        f'<form method="post" enctype="multipart/form-data" class="me-av-up">{csrf}<input type="hidden" name="action" value="avatar">'
        f'<label class="btn">{esc(t(req, "onb.photo"))}<input type="file" name="avatar" accept="image/png,image/jpeg,image/webp" hidden data-autosubmit data-crop="{esc(_crop_txt(req))}"'
        f'></label></form>{rm}<small class="muted">{esc(t(req, "me.avatar_hint"))}</small></div></div>')
    body = f'<div class="cols"><div>{av_card}{ui.card(t(req, "me.password"), form)}{views_tg.profile_card(req)}</div><div>' + \
        ui.card(t(req, "user.profile"), ui.table(["", ""], info, "kv")) + \
        ui.card(t(req, "me.sessions"), f'<p>{esc(t(req, "me.sessions_n", n=sessions))}</p>' + (
            f'<form method="post" data-confirm="{esc(t(req, "me.logout_others_confirm"))}">{ui.csrf_input(req)}'
            f'<button class="btn ghost danger" name="action" value="logout_others">{esc(t(req, "me.logout_others"))}</button></form>'
            if sessions > 1 else "")) + "</div></div>"
    return ui.layout(req, t(req, "me.title"), body)


# ---------------- Bo'limlar ----------------
def _logo_box(code):
    """Logo qutisi o'z rangida bo'ladigan bo'limlar (Falco - to'q yashil, Messenger'dagidek)."""
    from . import dept_cards
    bg = dept_cards.DARK_BOX.get(code)
    return f' style="background:{esc(bg)}"' if bg else ""


@route("/departments")
def departments(req):
    from . import dept_cards
    u = req.user
    ids = perms.visible_department_ids(u)
    rows = db.q("""SELECT d.*, (SELECT COUNT(*) FROM memberships m WHERE m.department_id=d.id) members,
                   (SELECT u.full_name FROM memberships m JOIN users u ON u.id=m.user_id WHERE m.department_id=d.id AND m.is_head=1 LIMIT 1) head,
                   (SELECT COUNT(*) FROM tasks t WHERE t.department_id=d.id AND t.status!='done' AND t.archived_at IS NULL) open_tasks,
                   (SELECT COUNT(*) FROM requests r WHERE r.to_department_id=d.id AND r.status IN ('new','accepted','in_progress')) inbox
                   FROM departments d""")
    rows = [r for r in rows if r["id"] in ids and (not r["is_hidden"] or perms.is_admin(u))]
    rows.sort(key=lambda r: (0 if r["is_active"] else 1, dept_cards.sort_key(r)))   # Messenger'dagidek ketma-ketlik
    cards = "".join(
        f'<a class="dcard" style="--c:{esc(r["color"])}" href="{esc(link(req, "/departments/%d" % r["id"]))}">'
        f'<div class="dl"{_logo_box(r["code"])}>{ui.logo_img(r["logo"], r["name"])}</div>'
        f'<div class="dm"><b>{esc(r["name"])}</b><code>{esc(r["subdomain"])}.{esc(db.setting("base_domain", "localhost"))}</code>'
        f'<span class="badge ut-{esc(r["unit_type"])}">{esc(t(req, "unit." + r["unit_type"]))}</span>'
        f'<span>{esc(t(req, "dept.head"))}: {esc(r["head"] or "—")}</span>'
        f'<span>{r["members"]} {esc(t(req, "dept.members_n"))} · {r["open_tasks"]} {esc(t(req, "dept.open_tasks_n"))} · {r["inbox"]} {esc(t(req, "dept.inbox_n"))}</span>'
        f'{"" if r["is_active"] else "<em>" + esc(t(req, "common.inactive")) + "</em>"}</div></a>' for r in rows)
    act = ""
    if perms.is_admin(u):
        act = f'<a class="btn" href="/departments/new">+ {esc(t(req, "dept.new"))}</a>'
    return ui.layout(req, t(req, "nav.departments"), f'<div class="dgrid">{cards}</div>' if cards else ui.empty(req), act)


@route(r"/departments/(?P<did>\d+)")
def department_detail(req, did, from_dash=False):
    u = req.user
    did = int(did)
    d = db.q1("SELECT * FROM departments WHERE id=?", (did,))
    if not d:
        raise HTTPError(404)
    require(perms.can_view_department(u, did))
    manage = perms.can_manage_department(u, did)
    month = db.today()[:7]
    members = db.q("""SELECT u.*, m.is_primary, m.is_head FROM memberships m JOIN users u ON u.id=m.user_id
                      WHERE m.department_id=? ORDER BY m.is_head DESC, u.full_name""", (did,))
    mrows = []
    for m in members:
        cost = (money(m["monthly_salary"]) if m["salary_paid"] else "—") if perms.can_view_hourly_cost(u, m["id"]) else '<span class="muted">🔒</span>'
        tags = (f'<span class="badge">{esc(t(req, "dept.head"))}</span>' if m["is_head"] else "") + \
               ("" if m["is_primary"] else f'<span class="badge soft">{esc(t(req, "dept.secondary"))}</span>')
        mrows.append([f'<a href="{esc(link(req, "/users/%d" % m["id"]))}">{esc(m["full_name"])}</a> {tags}',
                      esc(ui.role_label(req, m["role"], m)), cost])
    hrs = db.q1(f"SELECT COALESCE(SUM(l.hours),0) h, COALESCE(SUM({db.LOG_COST}),0) c FROM timelogs l WHERE l.department_id=? AND substr(l.work_date,1,7)=?",
                (did, month))
    inbox = db.q("SELECT * FROM requests WHERE to_department_id=? AND status NOT IN ('closed','cancelled','rejected') ORDER BY created_at DESC LIMIT 8", (did,))
    outbox = db.q("SELECT * FROM requests WHERE from_department_id=? AND status NOT IN ('closed','cancelled','rejected') ORDER BY created_at DESC LIMIT 8", (did,))
    if not perms.sees_all(u) and not manage:
        inbox = [r for r in inbox if perms.can_view_request(u, r)]
        outbox = [r for r in outbox if perms.can_view_request(u, r)]
    stats = [ui.stat(t(req, "dept.members"), len(members)),
             ui.stat(t(req, "dash.open_tasks"), db.q1("SELECT COUNT(*) c FROM tasks WHERE department_id=? AND status!='done' AND archived_at IS NULL", (did,))["c"]),
             ui.stat(t(req, "dept.incoming_open"), db.q1("SELECT COUNT(*) c FROM requests WHERE to_department_id=? AND status IN ('new','accepted','in_progress')", (did,))["c"]),
             ui.stat(t(req, "dept.hours_month"), hours(hrs["h"]))]
    if manage or perms.sees_all(u):
        stats.append(ui.stat(t(req, "dept.cost_month"), money(hrs["c"])))
    head = (f'<div class="dhead" style="--c:{esc(d["color"])}">{ui.logo_img(d["logo"], d["name"])}'
            f'<div><code>{esc(d["subdomain"])}.{esc(db.setting("base_domain", "localhost"))}</code><p>{esc(d["description"])}</p></div></div>')
    body = head + f'<div class="stats">{"".join(stats)}</div>'
    req_btn = f'<a class="btn sm" href="{esc(link(req, "/requests/new?" + qs(to=did)))}">+ {esc(t(req, "dept.ask_this"))}</a>' if did not in perms.member_dept_ids(u) else ""
    left = ui.card(t(req, "dept.inbox"), _req_rows(req, inbox), req_btn)
    left += ui.card(t(req, "dept.outbox"), _req_rows(req, outbox))
    left += ui.card(t(req, "dept.tasks"), _my_task_rows(req, "t.department_id=? AND t.status!='done'", (did,), 10),
                    f'<a class="btn sm ghost" href="{esc(link(req, "/tasks/all?" + qs(dept=did)))}">{esc(t(req, "common.all"))}</a>')
    right = ui.card(t(req, "dept.members"), ui.table([t(req, "user.name"), t(req, "user.role"), t(req, "user.hourly_cost")], mrows) or ui.empty(req))
    from .views_apps import app_tiles, visible_apps
    dept_apps = visible_apps(u, did)
    if dept_apps:
        body += ui.card(t(req, "apps.dept_systems"), app_tiles(req, dept_apps))
    body += f'<div class="cols"><div>{left}</div><div>{right}</div></div>'
    act = ""
    if perms.is_admin(u):
        act = f'<a class="btn ghost" href="/departments/{did}/edit">{esc(t(req, "common.edit"))}</a>'
    return ui.layout(req, d["name"], body, act)


def _logo_choices():
    d = os.path.join(db.BASE_DIR, "static", "logos")
    return sorted(f for f in os.listdir(d) if f.endswith(".png"))


@route(r"/departments/new", methods=("GET", "POST"))
@route(r"/departments/(?P<did>\d+)/edit", methods=("GET", "POST"))
def department_edit(req, did=None):
    require(perms.is_admin(req.user))
    d = db.row_dict(db.q1("SELECT * FROM departments WHERE id=?", (did,))) if did else None
    if did and not d:
        raise HTTPError(404)
    err = ""
    if req.method == "POST":
        data = {"name": req.f("name"), "code": req.f("code").lower(), "subdomain": req.f("subdomain").lower(),
                "color": req.f("color") or "#0061fe", "logo": req.f("logo"), "description": req.f("description"),
                "is_active": 1 if req.form.get("is_active") else 0}
        if data["logo"] not in _logo_choices():
            data["logo"] = "company.png"
        channel = safe_url(req.f("channel_url"))
        if channel is None:
            err = t(req, "cal.err_link")
        elif (not data["name"] or not re.fullmatch(r"[a-z0-9-]{2,30}", data["subdomain"]) or not re.fullmatch(r"[a-z0-9_-]{2,30}", data["code"])
                or not re.fullmatch(r"#[0-9a-fA-F]{6}", data["color"]) or data["subdomain"] in ("os", "www", "app", "admin", "api", "mail")):
            err = t(req, "err.invalid")
        elif db.q1("SELECT id FROM departments WHERE (subdomain=? OR code=?) AND id!=?", (data["subdomain"], data["code"], did or 0)):
            err = t(req, "dept.err_taken")
        else:
            if d:
                db.ex("UPDATE departments SET name=?, code=?, subdomain=?, color=?, logo=?, description=?, is_active=? WHERE id=?",
                      (*data.values(), did))
                db.audit(req.user["id"], "Department", int(did), d, data)
            else:
                did = db.ex("INSERT INTO departments(name, code, subdomain, color, logo, description, is_active, created_at) VALUES (?,?,?,?,?,?,?,?)",
                            (*data.values(), db.now()))
                db.audit(req.user["id"], "Department", did, None, data)
            db.ex("UPDATE departments SET channel_url=? WHERE id=?", (channel, did))
            rv = req.fi("reviewer")
            if rv and not db.q1("SELECT 1 FROM memberships WHERE user_id=? AND department_id=?", (rv, did)):
                rv = None
            db.ex("UPDATE departments SET reviewer_id=? WHERE id=?", (rv, did))
            ut = req.f("unit_type") if req.f("unit_type") in ("office", "engine", "foundation", "venture", "reserve") else "foundation"
            hs = req.fi("head_seat")
            db.ex("UPDATE departments SET unit_type=?, legal_entity=?, pnl_kind=?, head_seat_id=?, is_hidden=? WHERE id=?",
                  (ut, req.f("legal_entity")[:120], "pnl" if req.f("pnl_kind") == "pnl" else "cost",
                   hs if hs and db.q1("SELECT 1 FROM seats WHERE id=?", (hs,)) else None, 1 if req.form.get("is_hidden") else 0, did))
            raise Redirect(f"/departments/{did}?ok=common.saved")
        d = {**(d or {}), **data, "channel_url": req.f("channel_url"), "unit_type": req.f("unit_type"), "legal_entity": req.f("legal_entity"),
             "pnl_kind": req.f("pnl_kind"), "head_seat_id": req.fi("head_seat"), "is_hidden": 1 if req.form.get("is_hidden") else 0}
    d = d or {"name": "", "code": "", "subdomain": "", "color": "#0061fe", "logo": "company.png", "description": "", "is_active": 1,
              "channel_url": "", "unit_type": "foundation", "legal_entity": "M Company MChJ", "pnl_kind": "cost", "head_seat_id": None, "is_hidden": 0}
    utypes = ui.opt_list([(x, t(req, "unit." + x)) for x in ("office", "engine", "foundation", "venture", "reserve")], d.get("unit_type") or "foundation")
    pnls = ui.opt_list([("pnl", t(req, "pnlk.pnl")), ("cost", t(req, "pnlk.cost"))], d.get("pnl_kind") or "cost")
    hseats = ui.options(db.q("SELECT id, name FROM seats ORDER BY position"), d.get("head_seat_id"), empty="—")
    logos = ui.opt_list([(f, f) for f in _logo_choices()], d["logo"])
    form = f"""<form method="post" class="card form">{ui.csrf_input(req)}
{f'<div class="flash err">{esc(err)}</div>' if err else ''}
<div class="g2">
{ui.field(t(req, "common.name"), f'<input name="name" required value="{esc(d["name"])}">')}
{ui.field(t(req, "dept.code"), f'<input name="code" required pattern="[a-z0-9_-]{{2,30}}" value="{esc(d["code"])}">')}
{ui.field(t(req, "dept.subdomain"), f'<input name="subdomain" required pattern="[a-z0-9-]{{2,30}}" value="{esc(d["subdomain"])}">', t(req, "dept.subdomain_hint", base=db.setting("base_domain", "")))}
{ui.field(t(req, "dept.color"), f'<input name="color" type="color" value="{esc(d["color"])}">')}
{ui.field(t(req, "dept.logo"), f'<select name="logo">{logos}</select>')}
{ui.field(t(req, "dept.channel"), f'<input name="channel_url" type="url" maxlength="500" placeholder="https://t.me/+..." value="{esc(d.get("channel_url") or "")}">', t(req, "dept.channel_hint"))}
{ui.field(t(req, "dept.reviewer"), f'<select name="reviewer">{ui.options(_dept_people(did), d.get("reviewer_id"), empty=t(req, "dept.reviewer_head"))}</select>', t(req, "dept.reviewer_hint")) if did else ""}
{ui.field(t(req, "common.active"), f'<input type="checkbox" name="is_active" value="1" {"checked" if d["is_active"] else ""}>')}
{ui.field(t(req, "unit.type"), f'<select name="unit_type">{utypes}</select>')}
{ui.field(t(req, "unit.pnl"), f'<select name="pnl_kind">{pnls}</select>')}
{ui.field(t(req, "unit.legal"), f'<input name="legal_entity" maxlength="120" value="{esc(d.get("legal_entity") or "")}" placeholder="M Company MChJ">')}
{ui.field(t(req, "unit.head_seat"), f'<select name="head_seat">{hseats}</select>')}
{ui.field(t(req, "unit.hidden"), f'<input type="checkbox" name="is_hidden" value="1" {"checked" if d.get("is_hidden") else ""}>')}
</div>
{ui.field(t(req, "common.description"), f'<textarea name="description" rows="3">{esc(d["description"])}</textarea>')}
<button class="btn">{esc(t(req, "common.save"))}</button></form>"""
    if did:
        busy = _dept_usage(int(did))
        if busy:
            items = ", ".join(f"{t(req, 'dept.use_' + k)}: {n}" for k, n in busy)
            form += ui.card(t(req, "dept.delete"), f'<p class="muted">{esc(t(req, "dept.delete_blocked"))}</p><p><b>{esc(items)}</b></p>')
        else:
            form += ui.card(t(req, "dept.delete"),
                f'<form method="post" action="/departments/{int(did)}/delete" data-confirm="{esc(t(req, "dept.delete_confirm"))}">'
                f'{ui.csrf_input(req)}<p class="muted">{esc(t(req, "dept.delete_hint"))}</p>'
                f'<button class="btn danger">{esc(t(req, "dept.delete"))}</button></form>')
    return ui.layout(req, t(req, "dept.edit") if did else t(req, "dept.new"), form)


def _dept_people(did):
    return db.q("""SELECT u.id, u.full_name name FROM memberships m JOIN users u ON u.id=m.user_id
                   WHERE m.department_id=? AND u.is_active=1 ORDER BY m.is_head DESC, u.full_name""", (int(did),)) if did else []


DEPT_USES = (
    ("members", "SELECT COUNT(*) n FROM memberships m JOIN users u ON u.id=m.user_id WHERE m.department_id=? AND u.is_active=1"),
    ("tasks", "SELECT COUNT(*) n FROM tasks WHERE department_id=?"),
    ("requests", "SELECT COUNT(*) n FROM requests WHERE from_department_id=? OR to_department_id=?"),
    ("timelogs", "SELECT COUNT(*) n FROM timelogs WHERE department_id=?"),
    ("ventures", "SELECT COUNT(*) n FROM ventures WHERE lead_department_id=?"),
    ("sales", "SELECT (SELECT COUNT(*) FROM leads WHERE unit_id=?) + (SELECT COUNT(*) FROM deals WHERE unit_id=?) n"),
    ("money", "SELECT COUNT(*) n FROM transactions WHERE unit_id=?"),
)


def _dept_usage(did):
    """Bo'limni o'chirishga to'sqinlik qiladigan bog'liq yozuvlar: [(tur, soni)]."""
    out = []
    for k, sql in DEPT_USES:
        n = db.q1(sql, (did,) * sql.count("?"))["n"]
        if n:
            out.append((k, n))
    return out


@route(r"/departments/(?P<did>\d+)/delete", methods=("POST",))
def department_delete(req, did):
    """Bo'limni butunlay o'chirish: faqat ichida xodim, vazifa, so'rov, soat, savdo va pul yozuvi bo'lmasa."""
    require(perms.is_admin(req.user))
    d = db.q1("SELECT * FROM departments WHERE id=?", (int(did),))
    if not d:
        raise HTTPError(404)
    if _dept_usage(d["id"]):
        raise Redirect(f"/departments/{d['id']}/edit")
    # nofaol xodimlarning a'zoligi, kanal/tizim sozlamalari, tadbir nishonlari - CASCADE bilan ketadi
    # Bo'lim o'chirilsa - uning o'rinlari (seat) ham zaxiraga o'tadi (maqsad ro'yxatidan tushadi)
    db.ex("UPDATE seats SET unit_id=NULL, status='reserve' WHERE unit_id=?", (d["id"],))
    db.ex("UPDATE signups SET department_id=NULL WHERE department_id=?", (d["id"],))
    db.ex("DELETE FROM departments WHERE id=?", (d["id"],))
    db.audit(req.user["id"], "Department", d["id"], db.row_dict(d), {"event": "deleted"})
    raise Redirect("/departments?ok=dept.deleted")


# ---------------- Xodimlar ----------------
LEVELS = ("intern", "junior", "middle", "senior", "lead")


def _year_ahead():
    """Oylik boshlanish sanasi uchun yuqori chegara: bugundan bir yil keyin."""
    from datetime import date, timedelta
    return (date.fromisoformat(db.today()) + timedelta(days=366)).isoformat()


def _dmy(d):
    return f"{d[8:10]}.{d[5:7]}.{d[:4]}" if d and len(d) >= 10 else (d or "")
_PHONE_RX = re.compile(r"^\+998\d{9}$")
_TG_RX = re.compile(r"^[A-Za-z][A-Za-z0-9_]{4,31}$")


def _worker_ids():
    """Xodimlar ro'yxati faqat ishchilar: rahbariyat (CEO), admin va asoschi ko'rsatilmaydi."""
    founder = perms.founder_id()
    return {r["id"] for r in db.q("SELECT id, role FROM users") if r["role"] in ("head", "member", "executive") or r["id"] == founder}


def _crop_txt(req):
    return "|".join(t(req, k) for k in ("crop.title", "crop.hint", "crop.cancel", "crop.save"))


def _avatar(req, x, color=None, size=""):
    if x["avatar"] and files.avatar_ok(x["avatar"]):
        return f'<img class="pav {size}" src="{esc(link(req, "/users/%d/avatar?v=%s" % (x["id"], x["avatar"][:8])))}" alt="" loading="lazy">'
    initials = "".join(p[:1] for p in x["full_name"].split()[:2]).upper() or "?"
    st = f' style="--c:{esc(color)}"' if color else ""
    return f'<span class="pav ini {size}"{st}>{esc(initials)}</span>'


def _level_badge(req, level):
    return f'<span class="badge lv-{esc(level)}">{esc(t(req, "lvl." + level))}</span>' if level in LEVELS else ""


def _workload(ids):
    """{user_id: (loyihalar soni, band/bo'sh)} - ochiq vazifalar bo'yicha."""
    if not ids:
        return {}
    q = ",".join(str(int(i)) for i in ids)
    out = {i: (0, False) for i in ids}
    for r in db.q(f"""SELECT assignee_id uid,
                             COUNT(DISTINCT CASE WHEN board_id IS NOT NULL THEN 'b' || board_id
                                                 WHEN venture_id IS NOT NULL THEN 'v' || venture_id END) projects,
                             SUM(CASE WHEN status='in_progress' THEN 1 ELSE 0 END) busy
                      FROM tasks WHERE status!='done' AND archived_at IS NULL AND assignee_id IN ({q}) GROUP BY assignee_id"""):
        out[r["uid"]] = (r["projects"] or 0, bool(r["busy"]))
    return out


def _people_tabs(req, active):
    items = [("list", "/users", "ppl.tab_list"), ("work", "/users?tab=work", "ppl.tab_work")]
    return '<div class="tabs">' + "".join(
        f'<a class="{"on" if k == active else ""}" href="{esc(link(req, href))}">{esc(t(req, key))}</a>' for k, href, key in items) + "</div>"


def _bday_next(birth):
    """Keyingi tug'ilgan kungacha necha kun (yil ko'rsatilmaydi). Noma'lum bo'lsa None."""
    from datetime import date
    if not birth or len(birth) < 10:
        return None
    today = date.fromisoformat(db.today())
    try:
        d = date(today.year, int(birth[5:7]), int(birth[8:10]))
    except ValueError:                         # 29-fevral
        d = date(today.year, 3, 1)
    if d < today:
        try:
            d = d.replace(year=today.year + 1)
        except ValueError:
            d = date(today.year + 1, 3, 1)
    return (d - today).days


def _bday_text(req, birth):
    """Hammaga ko'rinadigan tug'ilgan kun: faqat kun va oy (yil va to'liq sana maxfiy)."""
    return f'{int(birth[8:10])}-{t(req, "cal.m" + str(int(birth[5:7]))).lower()}' if birth and len(birth) >= 10 else ""


def _bday_badge(req, r):
    n = _bday_next(r["birth_date"])
    if n is None or n > 7:
        return ""
    return f' <span class="bday" title="{esc(_bday_text(req, r["birth_date"]))}">🎂 {esc(t(req, "ppl.bday_today") if n == 0 else _bday_text(req, r["birth_date"]))}</span>'


def _birthdays(req, people):
    soon = sorted(((n, r) for r in people if r["is_active"] and (n := _bday_next(r["birth_date"])) is not None and n <= 30), key=lambda x: x[0])
    if not soon:
        return ""
    items = "".join(f'<a class="bd-item{" today" if n == 0 else ""}" href="{esc(link(req, "/users/%d" % r["id"]))}">'
                    f'{_avatar(req, r)}<span><b>{esc(r["full_name"])}</b><small>🎂 {esc(t(req, "ppl.bday_today") if n == 0 else _bday_text(req, r["birth_date"]))}</small></span></a>'
                    for n, r in soon[:8])
    return f'<section class="bdays"><h3>{esc(t(req, "ppl.bdays"))}</h3><div class="bd-list">{items}</div></section>'


def _people_work(req):
    """Work: kim nimaga hissa qo'shdi - tasdiqlangan vazifalar va bajarilgan arizalar (kirish/ilova ochish loglari emas:
    ular Admin > Audit jurnalida). Sarlavhani faqat vazifani ko'ra oladiganlar ko'radi."""
    u = req.user
    workers = _worker_ids()
    days = 30
    since = db.q1("SELECT date('now', ?) d", (f"-{days} day",))["d"]
    feed = []
    for x in db.q("""SELECT t.*, a.full_name aname, a.avatar aavatar, r.full_name rname, b.name bname, d.name dname, d.color dcolor
                     FROM tasks t JOIN users a ON a.id=t.assignee_id LEFT JOIN users r ON r.id=COALESCE(t.reviewer_id, t.creator_id)
                     LEFT JOIN boards b ON b.id=t.board_id LEFT JOIN departments d ON d.id=t.department_id
                     WHERE t.approved_at IS NOT NULL AND t.approved_at >= ? ORDER BY t.approved_at DESC LIMIT 60""", (since,)):
        if x["assignee_id"] not in workers:
            continue
        who = {"id": x["assignee_id"], "avatar": x["aavatar"], "full_name": x["aname"]}
        if perms.can_view_task(u, x):
            what = (f'<a href="{esc(link(req, "/tasks/%d" % x["id"]))}">{esc(x["title"])}</a>'
                    + (f' <span class="muted">· {esc(x["bname"])}</span>' if x["bname"] else ""))
        else:
            what = f'<span class="muted">{esc(t(req, "work.task_in", d=x["dname"] or "—"))}</span>'
        by = f' <span class="muted">· {esc(t(req, "work.approved_by", n=x["rname"]))}</span>' if x["rname"] and x["rname"] != x["aname"] else ""
        feed.append((x["approved_at"], f'<li>{_avatar(req, who, x["dcolor"])}<div><b>{esc(x["aname"])}</b> '
                                         f'<span class="wk-ok">✔ {esc(t(req, "work.done_task"))}</span> {what}{by}'
                                         f'<small class="muted">{esc(x["approved_at"][:16])}</small></div></li>'))
    for r in db.q("""SELECT q.*, a.full_name aname, a.avatar aavatar, f.name fname, d.name dname, d.color dcolor
                     FROM requests q JOIN users a ON a.id=q.assignee_id JOIN departments f ON f.id=q.from_department_id
                     JOIN departments d ON d.id=q.to_department_id
                     WHERE q.status IN ('done','closed') AND q.updated_at >= ? ORDER BY q.updated_at DESC LIMIT 40""", (since,)):
        if r["assignee_id"] not in workers:
            continue
        who = {"id": r["assignee_id"], "avatar": r["aavatar"], "full_name": r["aname"]}
        what = (f'<a href="{esc(link(req, "/requests/%d" % r["id"]))}">{esc(r["title"])}</a>' if perms.can_view_request(u, r)
                else f'<span class="muted">{esc(t(req, "work.request_for", d=r["fname"]))}</span>')
        feed.append((r["updated_at"], f'<li>{_avatar(req, who, r["dcolor"])}<div><b>{esc(r["aname"])}</b> '
                                      f'<span class="wk-ok">📨 {esc(t(req, "work.done_request", d=r["fname"]))}</span> {what}'
                                      f'<small class="muted">{esc(r["updated_at"][:16])}</small></div></li>'))
    feed.sort(key=lambda x: x[0], reverse=True)
    body = f'<ul class="feed">{"".join(f for _, f in feed[:60])}</ul>' if feed else ui.empty(req)
    # Natijalar jadvali (30 kun): faqat ko'rishga ruxsat berilgan odamlar bo'yicha
    board = []
    for p in db.q(f"""SELECT u.id, u.full_name, u.avatar,
                        (SELECT COUNT(*) FROM tasks t WHERE t.assignee_id=u.id AND t.approved_at >= ?) appr,
                        (SELECT COUNT(*) FROM tasks t WHERE t.assignee_id=u.id AND t.approved_at >= ? AND t.due_date IS NOT NULL AND t.due_date!=''
                                AND substr(COALESCE(t.completed_at, t.approved_at),1,10) <= t.due_date) ontime,
                        (SELECT COUNT(*) FROM tasks t WHERE t.assignee_id=u.id AND t.approved_at >= ? AND t.due_date IS NOT NULL AND t.due_date!='') withdue,
                        (SELECT COALESCE(SUM(hours),0) FROM timelogs l WHERE l.user_id=u.id AND l.work_date >= ?) hrs
                      FROM users u WHERE u.is_active=1""", (since, since, since, since)):
        if p["id"] in workers and (p["appr"] or p["hrs"]) and perms.can_view_work_stats(u, p["id"]):
            board.append(p)
    board.sort(key=lambda p: (-p["appr"], -p["hrs"]))
    lb = ""
    if board:
        lb = ui.card(t(req, "work.board", n=days), ui.table(
            [t(req, "ppl.members"), t(req, "ppl.approved"), t(req, "work.ontime"), t(req, "time.hours")],
            [[f'<div class="person">{_avatar(req, p)}<b>{esc(p["full_name"])}</b></div>', f'<b>{p["appr"]}</b>',
              f'{round(p["ontime"] * 100 / p["withdue"])}%' if p["withdue"] else "—", hours(p["hrs"])] for p in board]))
    head = f'<p class="muted">{esc(t(req, "work.lead", n=days))}</p>'
    return ui.layout(req, t(req, "ppl.title", n=len(workers)), _people_tabs(req, "work") + head
                     + lb + ui.card(t(req, "work.feed"), body))


@route(r"/users/(?P<uid>\d+)/toggle", methods=("POST",))
def user_toggle(req, uid):
    x = db.q1("SELECT * FROM users WHERE id=?", (int(uid),))
    if not x:
        raise HTTPError(404)
    require(perms.can_edit_user(req.user, x))
    if x["id"] == req.user["id"]:
        raise Redirect("/users?err=user.err_self_lock")
    new = 0 if x["is_active"] else 1
    db.ex("UPDATE users SET is_active=? WHERE id=?", (new, x["id"]))
    if not new:
        db.ex("DELETE FROM sessions WHERE user_id=?", (x["id"],))
    db.audit(req.user["id"], "User", x["id"], {"is_active": x["is_active"]}, {"is_active": new})
    raise Redirect("/users?ok=common.saved")


def _passport_file_field(req, uid, target):
    cur = ""
    if uid and target.get("passport_file"):
        cur = (f'<div class="pf-cur"><a href="/users/{int(uid)}/passport" target="_blank" rel="noopener">📄 {esc(t(req, "ppl.passport_file_view"))}</a>'
               f'<label class="chk"><input type="checkbox" name="remove_passport_file" value="1"> {esc(t(req, "file.remove"))}</label></div>')
    return (f'{cur}<label class="btn ghost sm pf-up">📎 {esc(t(req, "ppl.passport_file_pick"))}'
            f'<input type="file" name="passport_file" accept="image/png,image/jpeg,image/webp,application/pdf,.pdf" hidden data-fname></label>'
            f'<small class="pf-name muted"></small>')


@route(r"/users/new", methods=("GET", "POST"))
@route(r"/users/(?P<uid>\d+)/edit", methods=("GET", "POST"))
def user_edit(req, uid=None):
    me = req.user
    target = db.row_dict(db.q1("SELECT * FROM users WHERE id=?", (uid,))) if uid else None
    if uid and not target:
        raise HTTPError(404)
    require(perms.can_edit_user(me, target) if uid else perms.can_add_member(me))
    tid = int(uid) if uid else -1
    # Bo'limlar: qanday ma'lumotni kim ko'radi/kiritadi (Inner Circle qoidalari)
    can_sal = perms.can_view_salary(me, tid) if uid else (perms.can_add_member(me))
    can_priv = perms.can_view_private(me, tid)
    can_hr = perms.can_view_hr_notes(me)
    ceo = perms.is_ceo(me) or perms.is_admin(me)            # rank/admin huquqini to'liq beradi (admin - texnik)
    upper = ceo or perms.is_coo_any(me) or perms.in_culture(me)
    # Chief Officer faqat o'z bo'limiga va III-V rank bilan qo'sha oladi; Culture/COO - II-V; CEO - hammasi
    allowed_ranks = [str(r) for r in P2.RANKS if ceo or (upper and r >= 2) or r >= 3] + (["admin"] if ceo else [])
    own_depts = None if upper else perms.head_dept_ids(me)
    cur_ms = db.q("SELECT * FROM memberships WHERE user_id=? ORDER BY is_primary DESC", (uid or 0,))
    primary = next((m["department_id"] for m in cur_ms if m["is_primary"]), None)
    secondary = next((m["department_id"] for m in cur_ms if not m["is_primary"]), None)
    err = ""
    if req.method == "POST":
        first, last = req.f("first_name"), req.f("last_name")
        if "first_name" not in req.form and req.f("full_name"):  # eski forma: bitta F.I.Sh. maydoni
            first, _, last = req.f("full_name").partition(" ")
        phone = re.sub(r"[\s()\-]", "", req.f("phone"))
        if phone in ("+998", "998"):
            phone = ""
        if phone and not phone.startswith("+"):
            phone = "+" + phone
        tg = req.f("telegram").lstrip("@")
        salary_paid = 1 if req.form.get("salary_paid") else 0
        salary = min(max(0.0, req.ff("monthly_salary", 0)), 1e12) if salary_paid else 0.0
        salary_start = (req.f("salary_start") or None) if salary_paid else None
        # v2: rank (I-V) yoki Admin texnik roli; eski "role" maydoni ham qabul qilinadi
        rank_in = req.f("rank")
        if rank_in == "admin":
            role_in, rank_v = "admin", None
        elif rank_in in ("1", "2", "3", "4", "5"):
            rank_v = int(rank_in)
            role_in = P2.RANK_ROLE[rank_v]
        else:
            role_in = req.f("role")
            rank_v = None if role_in == "admin" else P2.ROLE_RANK.get(role_in, 4)
        # Telegram chat ID qo'lda kiritilmaydi: xodim o'zi bot orqali ulaydi (views_tg / telegram.py)
        v2x = {"rank": rank_v, "bonus_target": min(max(0.0, req.ff("bonus_target", 0)), 1e12) if salary_paid else 0.0,
               "commission_pct": min(max(0.0, req.ff("commission_pct", 0)), 100.0) if salary_paid else 0.0,
               "falco_level": (target or {}).get("falco_level") or ""}      # 2.48: formadan olib tashlandi, eski qiymat qoladi
        data = {"full_name": f"{first} {last}".strip(), "email": req.f("email").lower(), "phone": phone,
                "role": role_in, "hourly_cost": db.hourly_from_monthly(salary), "lang": (target or {}).get("lang") or "uz",      # 2.49: tilni xodim o'zi tanlaydi (forma maydoni yo'q)
                "is_active": 1 if req.form.get("is_active") else 0}
        extra = {"first_name": first, "last_name": last, "profession": req.f("profession")[:80], "level": req.f("level") if req.f("level") in LEVELS else "",
                 "telegram": tg, "birth_date": req.f("birth_date") or None, "address": (target or {}).get("address") or ""}
        _old = target or {}
        priv = {"passport": re.sub(r"\s+", "", req.f("passport")).upper()[:12], "pinfl": _old.get("pinfl") or "",
                "passport_issued": _old.get("passport_issued"), "passport_expires": _old.get("passport_expires")}
        hr = {k: req.f(k)[:1000] for k in ("hr_why", "hr_strengths", "hr_weaknesses", "hr_notes")}
        old = target or {}
        if not can_priv:          # ko'rmaydigan narsasini o'zgartira olmaydi: eski qiymat qoladi
            extra["birth_date"], extra["address"] = old.get("birth_date"), old.get("address") or ""
            priv = {k: old.get(k) or "" for k in priv}
        if not can_hr:
            hr = {k: old.get(k) or "" for k in hr}
        if not can_sal:
            salary_paid = old.get("salary_paid", 1) if uid else 1
            salary = old.get("monthly_salary") or 0.0
            salary_start = old.get("salary_start")
            v2x["bonus_target"], v2x["commission_pct"] = old.get("bonus_target") or 0, old.get("commission_pct") or 0
            data["hourly_cost"] = db.hourly_from_monthly(salary)
        primary, secondary = req.fi("primary"), req.fi("secondary")
        active_ids = {d["id"] for d in db.q("SELECT id FROM departments")}
        if own_depts is not None:
            active_ids &= own_depts
        if primary not in active_ids:
            primary = None
        if secondary not in active_ids:
            secondary = None
        pw, pw2 = req.form.get("password", ""), req.form.get("password2", req.form.get("password", ""))
        avatar_up = (req.files.get("avatar") or [None])[0]
        avatar_info, avatar_err = files.check(avatar_up, True) if avatar_up else (None, None)
        # Pasport skani: faqat rasm yoki PDF
        pass_up = (req.files.get("passport_file") or [None])[0] if can_priv else None
        pass_info, pass_err = files.check(pass_up, False) if pass_up else (None, None)
        if pass_info and pass_info[0] not in ("png", "jpg", "jpeg", "webp", "pdf"):
            pass_err = "ppl.err_passport_file"
        if not first or len(first) > 60 or len(last) > 60 or "@" not in data["email"] or data["role"] not in perms.ROLES:
            err = t(req, "err.invalid")
        elif (rank_in or ("admin" if role_in == "admin" else str(rank_v))) not in allowed_ranks:
            err = t(req, "ppl.err_rank")
        elif priv["pinfl"] and len(priv["pinfl"]) != 14:
            err = t(req, "ppl.err_pinfl")
        elif phone and not _PHONE_RX.match(phone):
            err = t(req, "ppl.err_phone")
        elif tg and not _TG_RX.match(tg):
            err = t(req, "ppl.err_telegram")
        elif extra["birth_date"] and (not valid_date(extra["birth_date"]) or not ("1940-01-01" <= extra["birth_date"] <= db.today())):
            err = t(req, "err.date")
        elif salary_start and (not valid_date(salary_start) or not ("2000-01-01" <= salary_start <= _year_ahead())):
            err = t(req, "err.date")
        elif avatar_err:
            err = t(req, avatar_err)
        elif pass_err:
            err = t(req, pass_err)
        elif any(priv[k] and not valid_date(priv[k]) for k in ("passport_issued", "passport_expires")):
            err = t(req, "err.date")
        elif priv["passport_issued"] and priv["passport_expires"] and priv["passport_expires"] <= priv["passport_issued"]:
            err = t(req, "ppl.err_passport_dates")
        elif data["role"] in ("head", "member") and not primary:
            err = t(req, "user.err_primary")
        elif secondary and secondary == primary:
            err = t(req, "user.err_same_dept")
        elif db.q1("SELECT id FROM users WHERE lower(email)=? AND id!=?", (data["email"], uid or 0)):
            err = t(req, "user.err_email")
        elif uid and int(uid) == req.user["id"] and ((perms.is_admin(me) and data["role"] != "admin") or not data["is_active"]):
            err = t(req, "user.err_self_lock")
        elif not uid and not pw:
            err = t(req, "user.err_password")
        elif pw and password_problem(pw, data["email"], data["full_name"]):
            err = t(req, password_problem(pw, data["email"], data["full_name"]))
        elif pw and pw != pw2:
            err = t(req, "me.err_match")
        else:
            if uid:
                db.ex("UPDATE users SET full_name=?, email=?, phone=?, role=?, hourly_cost=?, lang=?, is_active=? WHERE id=?",
                      (*data.values(), uid))
                if pw or not data["is_active"] or data["role"] != target["role"]:
                    # Parol, rol yoki faollik o'zgarsa - barcha kirishlar yopiladi (yangi huquqlar bilan qayta kiradi)
                    db.ex("DELETE FROM sessions WHERE user_id=?", (uid,))
                if pw:
                    db.ex("UPDATE users SET password_hash=? WHERE id=?", (hash_password(pw), uid))
                db.audit(req.user["id"], "User", int(uid), target, {**data, **extra})
            else:
                uid = db.ex("INSERT INTO users(full_name, email, phone, role, hourly_cost, lang, is_active, password_hash, created_at) VALUES (?,?,?,?,?,?,?,?,?)",
                            (*data.values(), hash_password(pw), db.now()))
                db.audit(req.user["id"], "User", uid, None, {**data, **extra})
            db.ex("""UPDATE users SET first_name=?, last_name=?, profession=?, level=?, telegram=?, birth_date=?, address=? WHERE id=?""",
                  (*extra.values(), uid))
            db.ex("UPDATE users SET monthly_salary=?, salary_start=?, salary_paid=? WHERE id=?", (salary, salary_start, salary_paid, uid))
            db.ex("UPDATE users SET rank=?, bonus_target=?, commission_pct=?, falco_level=? WHERE id=?", (*v2x.values(), uid))
            db.ex("UPDATE users SET passport=?, pinfl=?, passport_issued=?, passport_expires=?, hr_why=?, hr_strengths=?, hr_weaknesses=?, hr_notes=? WHERE id=?",
                  (*priv.values(), *hr.values(), uid))
            if pass_up:
                oldp = db.q1("SELECT passport_file FROM users WHERE id=?", (uid,))["passport_file"]
                db.ex("UPDATE users SET passport_file=?, passport_file_mime=? WHERE id=?",
                      (files.save_avatar(pass_up, pass_info, oldp), pass_info[1], uid))
                db.audit(req.user["id"], "User", int(uid), None, {"event": "passport_file_uploaded"})
            elif can_priv and req.form.get("remove_passport_file") == "1":
                files.remove_file(db.q1("SELECT passport_file FROM users WHERE id=?", (uid,))["passport_file"])
                db.ex("UPDATE users SET passport_file='', passport_file_mime='' WHERE id=?", (uid,))
                db.audit(req.user["id"], "User", int(uid), None, {"event": "passport_file_removed"})
            cap = req.fi("capacity")
            if cap and 1 <= cap <= 20:
                db.ex("UPDATE users SET capacity=? WHERE id=?", (cap, uid))
            if avatar_up:
                old = db.q1("SELECT avatar FROM users WHERE id=?", (uid,))["avatar"]
                db.ex("UPDATE users SET avatar=? WHERE id=?", (files.save_avatar(avatar_up, avatar_info, old), uid))
            elif req.form.get("remove_avatar") == "1":
                files.remove_file(db.q1("SELECT avatar FROM users WHERE id=?", (uid,))["avatar"])
                db.ex("UPDATE users SET avatar='' WHERE id=?", (uid,))
            before = [dict(m) for m in cur_ms]
            db.ex("DELETE FROM memberships WHERE user_id=?", (uid,))
            if primary:
                db.ex("INSERT INTO memberships(user_id, department_id, is_primary, is_head) VALUES (?,?,1,?)",
                      (uid, primary, 1 if data["role"] == "head" else 0))
            if secondary:
                db.ex("INSERT INTO memberships(user_id, department_id, is_primary, is_head) VALUES (?,?,0,0)", (uid, secondary))
            db.audit(req.user["id"], "Membership", int(uid), {"memberships": before}, {"primary": primary, "secondary": secondary})
            raise Redirect(f"/users/{uid}?ok=common.saved")
        target = {**(target or {}), **data, **extra, **v2x, **priv, **hr, "monthly_salary": salary, "salary_start": salary_start,
                  "salary_paid": salary_paid}
    target = target or {"full_name": "", "email": "", "phone": "", "role": "member", "hourly_cost": 0, "monthly_salary": 0, "salary_start": db.today(), "salary_paid": 1, "lang": "uz", "is_active": 1,
                        "rank": 4, "bonus_target": 0, "commission_pct": 0, "falco_level": "",
                        "first_name": "", "last_name": "", "profession": "", "level": "", "telegram": "", "birth_date": "", "address": "",
                        "avatar": ""}
    first = target.get("first_name") or target["full_name"].partition(" ")[0]
    last = target.get("last_name") or target["full_name"].partition(" ")[2]
    depts = ui.form_depts(selected={primary, secondary}, staffing=True, scope=own_depts)
    cur_rank = "admin" if target["role"] == "admin" else str(target.get("rank") or P2.ROLE_RANK.get(target["role"], 4))
    roles = ui.opt_list([(str(r), f'{ui.ROMAN[r]} · {t(req, "rank." + str(r))}') for r in P2.RANKS if str(r) in allowed_ranks]
                        + ([("admin", t(req, "rank.admin"))] if "admin" in allowed_ranks else []), cur_rank)
    langs = ui.opt_list([("uz", "O'zbekcha"), ("ru", "Русский"), ("en", "English")], target["lang"])
    levels = ui.opt_list([("", t(req, "ppl.choose_level"))] + [(k, t(req, "lvl." + k)) for k in LEVELS], target.get("level") or "")
    pw_req = "" if uid else " required"
    avatar = (f'<img src="/users/{uid}/avatar?v={esc(target["avatar"][:8])}" alt="">' if uid and target.get("avatar") else '<span class="pav-empty">👤</span>')
    remove = (f'<label class="chk"><input type="checkbox" name="remove_avatar" value="1"> {esc(t(req, "file.remove_image"))}</label>'
              if uid and target.get("avatar") else "")
    tg_btns, tg_forms = views_tg.admin_block(req, target)
    F = ui.field
    sec = lambda key, body, cls="": f'<fieldset class="mf-sec {cls}"><legend>{esc(t(req, key))}</legend><div class="mf-grid">{body}</div></fieldset>'
    personal = (
        F(t(req, "user.phone"), f'<input name="phone" type="tel" inputmode="tel" value="{esc(target["phone"] or "+998")}" placeholder="+998901234567">')
        + F(t(req, "ppl.telegram"), f'<div class="pre"><span>@</span><input name="telegram" maxlength="33" value="{esc(target.get("telegram") or "")}" placeholder="username"></div>'))
    private = (
        F(t(req, "ppl.birth"), f'<input type="date" name="birth_date" min="1940-01-01" max="{db.today()}" value="{esc(target.get("birth_date") or "")}">',
          t(req, "ppl.birth_hint"))
        + F(t(req, "ppl.passport"), f'<input name="passport" maxlength="12" autocomplete="off" value="{esc(target.get("passport") or "")}" placeholder="AA1234567">')
        + F(t(req, "ppl.passport_file"), _passport_file_field(req, uid, target), t(req, "ppl.passport_file_hint"))) if can_priv else ""
    hrsec = "".join(
        f'<div class="mf-wide">' + F(t(req, "ppl." + k), f'<textarea name="{k}" rows="2" maxlength="1000">{esc(target.get(k) or "")}</textarea>') + "</div>"
        for k in ("hr_why", "hr_strengths", "hr_weaknesses", "hr_notes")) if can_hr else ""
    access = (
        F(t(req, "login.password") + ("" if uid else " *"), f'<div class="pw"><input name="password" type="password" minlength="10" maxlength="128" autocomplete="new-password"{pw_req} data-pwmeter="pwm"><button type="button" class="pw-eye" data-pwtoggle aria-label="{esc(t(req, "reg.show_pw"))}">👁</button></div><div class="pwm" id="pwm"><i></i><span data-l1="{esc(t(req, "reg.pw1"))}" data-l2="{esc(t(req, "reg.pw2"))}" data-l3="{esc(t(req, "reg.pw3"))}"></span></div>', t(req, "user.password_hint") if uid else t(req, "me.rules"))
        + F(t(req, "me.new2") + ("" if uid else " *"), f'<input name="password2" type="password" minlength="10" maxlength="128" autocomplete="new-password"{pw_req}>')
        + (f'<div class="mf-wide">{tg_btns}</div>' if tg_btns else ""))
    role = (
        F(t(req, "user.rank") + " *", f'<select name="rank">{roles}</select>', t(req, "user.rank_hint"))
        + F(t(req, "user.primary_dept") + " *", f'<select name="primary">{ui.options(depts, primary, empty=t(req, "reg.choose_dept"))}</select>')
        + F(t(req, "user.secondary_dept"), f'<select name="secondary">{ui.options(depts, secondary, empty="—")}</select>', t(req, "user.secondary_hint"))
        + F(t(req, "ppl.profession"), f'<input name="profession" maxlength="80" value="{esc(target.get("profession") or "")}" placeholder="{esc(t(req, "ppl.profession_ph"))}">')
        + F(t(req, "ppl.level"), f'<select name="level">{levels}</select>')
        + F(t(req, "ppl.capacity"), f'<input name="capacity" type="number" min="1" max="20" value="{esc(target.get("capacity") or 5)}">', t(req, "ppl.capacity_hint")))
    salary = (
        f'<div class="mf-wide"><label class="chk"><input type="checkbox" name="salary_paid" value="1" {"checked" if target.get("salary_paid", 1) else ""}> {esc(t(req, "user.salary_paid"))}</label>'
        f'<small class="muted salary-note">{esc(t(req, "user.salary_paid_hint"))}</small></div>'
        f'<div class="mf-wide mf-grid salary-box" data-showif="salary_paid=1">'
        + F(t(req, "user.hourly_cost"), f'<input name="monthly_salary" type="number" min="0" step="10000" value="{esc(int(target.get("monthly_salary") or 0))}">', t(req, "user.salary_hint", h=db.month_hours()))
        + F(t(req, "user.salary_start"), f'<input type="date" name="salary_start" min="2000-01-01" max="{_year_ahead()}" value="{esc(target.get("salary_start") or "")}">', t(req, "user.salary_start_hint"))
        + F(t(req, "user.bonus_target"), f'<input name="bonus_target" type="number" min="0" step="10000" value="{int(target.get("bonus_target") or 0)}">')
        + F(t(req, "user.commission_pct"), f'<input name="commission_pct" type="number" min="0" max="100" step="0.5" value="{(target.get("commission_pct") or 0):g}">')
        + '</div>')
    form = f"""<form method="post" class="card form mform mform2" enctype="multipart/form-data">{ui.csrf_input(req)}
{f'<div class="flash err" role="alert">{esc(err)}</div>' if err else ''}
<div class="mf-head">
<div class="up-avatar">{avatar}<label class="btn ghost sm">{esc(t(req, "ppl.upload_avatar"))} 📎<input type="file" name="avatar" accept="{files.ACCEPT_IMAGE}" hidden data-crop="{esc(_crop_txt(req))}"></label>{remove}</div>
<div class="mf-grid mf-id">
{F(t(req, "ppl.first_name") + " *", f'<input name="first_name" required maxlength="60" autocomplete="off" value="{esc(first)}" placeholder="{esc(t(req, "ppl.first_name"))}">')}
{F(t(req, "ppl.last_name") + " *", f'<input name="last_name" maxlength="60" autocomplete="off" value="{esc(last)}" placeholder="{esc(t(req, "ppl.last_name"))}">')}
<div class="mf-wide">{F(t(req, "user.email") + " *", f'<input name="email" type="email" required autocomplete="off" value="{esc(target["email"])}" placeholder="name@mcompany.uz">')}</div>
<label class="chk mf-wide"><input type="checkbox" name="is_active" value="1" {"checked" if target["is_active"] else ""}> {esc(t(req, "common.active"))}</label>
</div>
</div>
{sec("ppl.sec.role", role, "mf-3")}
{sec("ppl.sec.personal", personal)}
{sec("ppl.sec.private", private, "mf-lock") if private else ""}
<div class="mf-two">{sec("ppl.sec.access", access)}{sec("ppl.sec.salary", salary) if can_sal else ""}</div>
{sec("ppl.sec.hr", hrsec, "mf-lock") if hrsec else ""}
<div class="evfoot"><a class="btn ghost" href="{"/users/%d" % int(uid) if uid else "/users"}">{esc(t(req, "common.cancel"))}</a><button class="btn">{esc(t(req, "ppl.save"))}</button></div>
</form>{tg_forms}"""
    return ui.layout(req, t(req, "user.edit") if uid else t(req, "ppl.add"), form)
