"""HTML shablonlar va komponentlar."""
import json
import os

from . import config, db, perms
from .i18n import LANG_NAMES, LANGS, t
from .web import STATIC_DIR, esc, link, main_url, site_url



_LOGO_DIR = os.path.join(STATIC_DIR, "logos")


def logo_exists(name):
    fn = os.path.basename(name or "")
    return bool(fn) and os.path.isfile(os.path.join(_LOGO_DIR, fn))


def logo_img(name, label="", alt=""):
    """Bo'lim logotipi. Fayl yo'q bo'lsa - nomning bosh harfi (buzilgan rasm va chiqib ketgan matn o'rniga)."""
    fn = os.path.basename(name or "")
    if fn and os.path.isfile(os.path.join(_LOGO_DIR, fn)):
        return f'<img src="{asset("logos/" + fn)}" alt="{esc(alt)}">'
    return f'<span class="logo-ph" aria-hidden="true">{esc((label or "?")[:1].upper())}</span>'

def asset(name):
    """Statik fayl havolasi + versiya (fayl o'zgarganda brauzer eski keshni emas, yangisini yuklaydi)."""
    try:
        v = int(os.path.getmtime(os.path.join(STATIC_DIR, name)))
    except OSError:
        v = 0
    return f"/static/{name}?v={v}"

ICONS = {
    "send": '<path d="M21 3L10 14"/><path d="M21 3l-7 18-4-7-7-4z"/>',
    "phone": '<path d="M5 3h4l2 5-2.5 1.5a11 11 0 0 0 6 6L16 13l5 2v4a2 2 0 0 1-2 2A16 16 0 0 1 3 5a2 2 0 0 1 2-2z"/>',
    "lock": '<rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/>',
    "coin": '<circle cx="12" cy="12" r="8.5"/><path d="M14.5 9.5c-.5-1-1.5-1.5-2.5-1.5-1.4 0-2.5.8-2.5 2s1.1 1.6 2.5 2 2.5.8 2.5 2-1.1 2-2.5 2c-1 0-2-.5-2.5-1.5M12 6.5V8M12 16v1.5"/>',
    "repeat": '<path d="M17 2l3 3-3 3"/><path d="M4 11V9a4 4 0 0 1 4-4h12"/><path d="M7 22l-3-3 3-3"/><path d="M20 13v2a4 4 0 0 1-4 4H4"/>',
    "wallet": '<path d="M4 7h14a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a1 1 0 0 1-1-1z"/><path d="M4 7V6a2 2 0 0 1 2-2h10v3"/><path d="M16 13.5h2"/>',
    "gauge": '<path d="M4 18a8 8 0 1 1 16 0"/><path d="M12 18l4-6"/><circle cx="12" cy="18" r="1"/>',
    "org": '<rect x="9" y="3" width="6" height="5" rx="1"/><rect x="3" y="16" width="6" height="5" rx="1"/><rect x="15" y="16" width="6" height="5" rx="1"/><path d="M12 8v4M6 16v-2h12v2"/>',
    "home": '<path d="M3 11l9-7 9 7v9a1 1 0 0 1-1 1h-5v-6H9v6H4a1 1 0 0 1-1-1z"/>',
    "inbox": '<path d="M4 4h16v10h-5l-1 3h-4l-1-3H4z"/><path d="M4 14v6h16v-6"/>',
    "check": '<rect x="4" y="4" width="16" height="16" rx="3"/><path d="M8 12l3 3 5-6"/>',
    "clock": '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    "flag": '<path d="M5 21V4"/><path d="M5 4h11l-2 4 2 4H5"/>',
    "rocket": '<path d="M12 3c4 2 6 6 6 10l-3 3H9l-3-3c0-4 2-8 6-10z"/><circle cx="12" cy="10" r="2"/><path d="M9 16l-2 5 5-2 5 2-2-5"/>',
    "grid": '<rect x="4" y="4" width="7" height="7" rx="1.5"/><rect x="13" y="4" width="7" height="7" rx="1.5"/><rect x="4" y="13" width="7" height="7" rx="1.5"/><rect x="13" y="13" width="7" height="7" rx="1.5"/>',
    "users": '<circle cx="9" cy="8" r="3.5"/><path d="M2.5 20c.8-3.5 3.4-5.5 6.5-5.5s5.7 2 6.5 5.5"/><path d="M16 4.5a3.5 3.5 0 0 1 0 7M18 14.8c2 .8 3.2 2.6 3.6 5.2"/>',
    "chart": '<path d="M4 20V4M4 20h16"/><rect x="7" y="11" width="3" height="6"/><rect x="12" y="7" width="3" height="10"/><rect x="17" y="13" width="3" height="4"/>',
    "log": '<path d="M6 3h9l4 4v14H6z"/><path d="M9 11h7M9 15h7M9 7h4"/>',
    "globe": '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c3 3 3 15 0 18M12 3c-3 3-3 15 0 18"/>',
    "gear": '<circle cx="12" cy="12" r="3"/><path d="M12 2v3M12 19v3M2 12h3M19 12h3M4.9 4.9l2.1 2.1M17 17l2.1 2.1M4.9 19.1L7 17M17 7l2.1-2.1"/>',
    "bell": '<path d="M6 16V11a6 6 0 0 1 12 0v5l2 2H4z"/><path d="M10 20a2 2 0 0 0 4 0"/>',
    "apps": '<rect x="3" y="3" width="8" height="8" rx="2"/><path d="M15 7h6M18 4v6"/><rect x="3" y="13" width="8" height="8" rx="2"/><rect x="13" y="13" width="8" height="8" rx="2"/>',
    "calendar": '<rect x="3.5" y="5" width="17" height="15.5" rx="2.5"/><path d="M3.5 10h17M8 3v4M16 3v4"/><path d="M8 14h2M12 14h2M8 17h2"/>',
    "chat": '<path d="M4 5h16v11H9l-5 4z"/><path d="M8 9.5h8M8 12.5h5"/>',
    "attend": '<rect x="3.5" y="5" width="17" height="15.5" rx="2.5"/><path d="M3.5 10h17M8 3v4M16 3v4"/><path d="M9 15l2 2 4-4"/>',
    "shield": '<path d="M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z"/>',
    "archive": '<rect x="3" y="4" width="18" height="4" rx="1"/><path d="M5 8v11a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1V8"/><path d="M10 12h4"/>',
    "star": '<path d="M12 3.5l2.6 5.3 5.9.9-4.3 4.1 1 5.8L12 16.9l-5.2 2.7 1-5.8-4.3-4.1 5.9-.9z"/>',
    "sun": '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>',
    "moon": '<path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5z"/>',
    "user": '<circle cx="12" cy="8" r="4"/><path d="M4 21c1-4 4.2-6 8-6s7 2 8 6"/>',
    "logout": '<path d="M15 4h3a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2h-3"/><path d="M10 17l-5-5 5-5"/><path d="M5 12h11"/>',
    "useradd": '<circle cx="10" cy="8" r="3.5"/><path d="M3.5 20c.8-3.5 3.4-5.5 6.5-5.5 1.6 0 3 .5 4.2 1.4"/><path d="M18 14v6M15 17h6"/>',
}


def icon(name, size=18):
    return (f'<svg class="ic" width="{size}" height="{size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
            f'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">{ICONS.get(name, "")}</svg>')


THEMES = ("light", "dark")
THEME_COOKIE = "mos_theme"


def theme_of(req):
    """Rejim: cookie'da saqlangan tanlov (har bir qurilmada alohida). Tanlanmagan bo'lsa - qorong'u (MOS 2.0 standarti)."""
    v = (getattr(req, "cookies", {}) or {}).get(THEME_COOKIE, "")
    return v if v in THEMES else "dark"


def theme_html_attr(req):
    th = theme_of(req)
    return f' data-theme="{th}"' if th else ""


def theme_meta(req):
    th = theme_of(req)
    return f'<meta name="color-scheme" content="{th or "light dark"}">'


def theme_button(req, cls="themebtn"):
    """Rejimni almashtirish tugmasi (app.js boshqaradi, cookie butun domen uchun saqlanadi)."""
    cd = db.setting("cookie_domain", "") or ""
    label = esc(t(req, "nav.theme"))
    return (f'<button type="button" class="{cls}" data-theme-toggle data-cd="{esc(cd)}" aria-label="{label}" title="{label}">'
            f'<span class="th-sun">{icon("sun")}</span><span class="th-moon">{icon("moon")}</span></button>')


def _is_founder(u):
    if not u:
        return False
    from . import ledger
    return ledger.is_founder(u) or perms.is_founder(u)


def role_label(req, role, user=None):
    """Rol yorlig'i. Asoschi (texnik roli admin bo'lsa ham) - 'Asoschi'."""
    if user is not None and _is_founder(user):
        return t(req, "role.founder")
    return t(req, "role." + role)


ROMAN = {1: "I", 2: "II", 3: "III", 4: "IV", 5: "V"}


def person_rank(req, u):
    """Rank yorlig'i: 'II · Kengash'. Admin - texnik rol."""
    from . import perms_v2 as P
    if _is_founder(u):
        return ROMAN[1] + " · " + t(req, "rank.1")
    r = P.rank(u)
    return t(req, "rank.admin") if r is None else ROMAN[r] + " · " + t(req, "rank." + str(r))


def status_key(kind, status):
    if kind == "req" and status == "new":
        return "req.new_status"
    return kind + "." + status


def status_badge(req, kind, status):
    return f'<span class="badge st-{esc(status)}">{esc(t(req, status_key(kind, status)))}</span>'


def prio_badge(req, p):
    return f'<span class="badge pr-{esc(p)}">{esc(t(req, "prio." + p))}</span>'


def due(req, d, done=False):
    """Muddat: o'tib ketgan bo'lsa qizil, bugun bo'lsa sariq."""
    if not d:
        return '<span class="muted">—</span>'
    today = db.today()
    if not done and d < today:
        return f'<span class="due late" title="{esc(t(req, "due.late"))}">⚠ {esc(d)}</span>'
    if not done and d == today:
        return f'<span class="due today">{esc(t(req, "due.today"))}</span>'
    return f'<span class="due">{esc(d)}</span>'


def dept_chip(d, name_key="name"):
    if d is None:
        return ""
    return (f'<span class="dchip" style="--c:{esc(d["color"])}"><i></i>{esc(d[name_key])}</span>')


def dept_chip_by_id(dept_id):
    d = db.q1("SELECT * FROM departments WHERE id=?", (dept_id,)) if dept_id else None
    return dept_chip(d)


def options(rows, selected=None, value="id", label="name", empty=None):
    out = []
    if empty is not None:
        out.append(f'<option value="">{esc(empty)}</option>')
    for r in rows:
        v = r[value]
        sel = " selected" if selected is not None and str(v) == str(selected) else ""
        out.append(f'<option value="{esc(v)}"{sel}>{esc(r[label])}</option>')
    return "".join(out)


def opt_list(pairs, selected=None):
    return "".join(
        f'<option value="{esc(v)}"{" selected" if str(v) == str(selected) else ""}>{esc(lbl)}</option>'
        for v, lbl in pairs)


def csrf_input(req):
    return f'<input type="hidden" name="csrf" value="{esc(req.session["csrf"])}">' if req.session else ""


def empty(req, text_key="common.empty"):
    return f'<div class="empty"><span>○</span>{esc(t(req, text_key))}</div>'


NAV = [
    ("nav.group_work", [("/", "home", "nav.dashboard"), ("/calendar", "calendar", "nav.calendar"),
                        ("/tasks", "check", "nav.tasks"), ("/messenger", "chat", "nav.messenger"),
                        ("/users", "users", "nav.users"), ("/tasks/archive", "archive", "nav.archive")]),
    ("nav.group_revenue", [("/sales", "coin", "nav.sales"), ("/retainers", "repeat", "nav.retainers"),
                           ("/money", "wallet", "nav.money"), ("/council", "gauge", "nav.council")]),
    ("nav.group_company", [("/org", "org", "nav.org"), ("/bottlenecks", "flag", "nav.bottlenecks"), ("/departments", "grid", "nav.departments"),
                           ("/recognition", "star", "nav.recognition"), ("/ventures", "rocket", "nav.ventures"), ("/reports", "chart", "nav.reports"),
                           ("/signups", "useradd", "nav.signups"), ("/apps", "apps", "nav.apps"), ("/permissions", "shield", "nav.permissions")]),
]
ADMIN_NAV = ("nav.admin", [("/admin/apps", "apps", "apps.manage"), ("/admin/audit", "log", "nav.audit"),
                           ("/admin/translations", "globe", "nav.translations"), ("/admin/settings", "gear", "nav.settings")])


def requests_pending(u):
    """2.45: so'rovlar nishoni = "Mendan kutilmoqda"dagi qatorlar soni."""
    from . import rq2
    return rq2.todo_count(u)


TEAM_NAV = ("/", "/calendar", "/tasks", "/messenger", "/users", "/tasks/archive")


def nav(req):
    u = req.user
    pending = requests_pending(u)
    groups = list(NAV) + ([ADMIN_NAV] if perms.can_admin_panel(u) else [])
    cur = req.path
    out = []
    # Jamoaga hozircha faqat tayyor bo'limlar; qolganlari (ishlanmoqda) - faqat Founder/CEO va adminga
    team_only = not (perms.is_founder(u) or perms.is_admin(u))
    for gkey, items in groups:
        shown = [it for it in items if _nav_visible(u, it[0]) and (not team_only or it[0] in TEAM_NAV)]
        if not shown:
            continue
        out.append(f'<div class="navsep">{esc(t(req, gkey))}</div>')
        for href, ic, key in shown:
            if href == "/tasks" and cur.startswith("/tasks/archive"):
                active = False                    # Arxiv - alohida menyu bandi
            else:
                active = (cur == href or (href != "/" and cur.startswith(href + "/")) or (href == "/tasks" and cur.startswith("/boards"))
                          or (href == "/sales" and cur.startswith("/sales/"))
                          or (href == "/messenger" and (cur == "/requests" or cur.startswith("/requests/"))))
            badge = ""
            if href == "/messenger":  # Messenger = xabarlar + bo'limlararo arizalar
                n = perms.feedback_unread(u) + pending
                badge = f'<b class="nb" aria-label="{n}">{n}</b>' if n else ""
            elif href == "/money":
                from . import approvals
                n = len(approvals.pending_for(u))
                badge = f'<b class="nb" aria-label="{n}">{n}</b>' if n else ""
            elif href == "/tasks":
                from .views_work import my_action_count
                n = my_action_count(u)
                badge = f'<b class="nb" aria-label="{n}">{n}</b>' if n else ""
            elif href == "/signups":
                n = pending_signups(u)
                badge = f'<b class="nb" aria-label="{n}">{n}</b>' if n else ""
            aria = ' aria-current="page"' if active else ""
            target = "/tasks/my" if href == "/tasks" else href
            out.append(f'<a class="{"on" if active else ""}"{aria} href="{esc(link(req, target))}">{icon(ic)}<span>{esc(t(req, key))}</span>{badge}</a>')
    return "".join(out)


def bottom_nav(req):
    """Telefon uchun pastki menyu: eng ko'p ishlatiladigan 4 bo'lim + menyu."""
    u = req.user
    from .views_work import my_action_count
    cur = req.path
    nt = my_action_count(u)
    nm = perms.feedback_unread(u) + requests_pending(u)
    items = [("/", "home", "nav.dashboard", 0, cur == "/"),
             ("/tasks/my", "check", "nav.tasks", nt, cur.startswith("/tasks") or cur.startswith("/boards")),
             ("/messenger", "chat", "nav.messenger", nm, cur.startswith("/messenger") or cur.startswith("/requests"))]
    if _nav_visible(u, "/calendar"):
        items.append(("/calendar", "calendar", "nav.calendar", 0, cur.startswith("/calendar")))
    out = "".join(
        f'<a class="{"on" if on else ""}" href="{esc(link(req, h))}">{icon(ic, 22)}<span>{esc(t(req, k))}</span>'
        + (f'<b class="nb">{n}</b>' if n else "") + "</a>" for h, ic, k, n, on in items)
    return f'<nav class="bnav" aria-label="{esc(t(req, "a11y.menu"))}">{out}</nav>'


def _nav_visible(u, href):
    """Menyu bandi rank/rolga qarab: har bir xodim faqat o'ziga ruxsat berilgan bo'limlarni ko'radi."""
    from . import perms_v2 as P
    if href == "/signups":
        return False                      # MOS 2.0: ro'yxatdan o'tish yo'q
    if href == "/recognition":
        from . import rituals
        return rituals.can_pick(u)
    if P.is_contributor(u) and href in ("/departments", "/users", "/reports", "/apps", "/permissions", "/org", "/ventures", "/calendar"):
        return False
    rules = {"/sales": P.can_view_sales, "/retainers": P.can_view_retainers, "/money": lambda x: P.can_request_money(x) or P.is_admin(x),
             "/council": P.can_view_council, "/org": P.can_view_org, "/bottlenecks": P.can_view_org}
    return rules.get(href, lambda x: True)(u)


def pending_signups(u):
    """Foydalanuvchi ko'rib chiqishi mumkin bo'lgan, kutilayotgan ro'yxatdan o'tish arizalari soni."""
    if perms.is_admin(u):
        return db.q1("SELECT COUNT(*) c FROM signups WHERE status='pending'")["c"]
    ids = ",".join(str(i) for i in perms.head_dept_ids(u)) or "0"
    return db.q1(f"SELECT COUNT(*) c FROM signups WHERE status='pending' AND department_id IN ({ids})")["c"]


def subtitle(req):
    """Har bir sahifa tepasida bir qatorli tushuntirish (sub.<bo'lim> kaliti)."""
    seg = req.path.strip("/").split("/")
    key = "sub." + (seg[0] or "home") + (("." + seg[1]) if seg[0] == "admin" and len(seg) > 1 else "")
    if len(seg) > 1 and seg[0] != "admin":
        return ""
    txt = t(req, key)
    return f'<p class="sub">{esc(txt)}</p>' if txt != key else ""


def on_accent(hex_color):
    """Rang ochiq bo'lsa (masalan Media sarig'i) tugma matni qora, aks holda oq - o'qilishi uchun."""
    try:
        h = hex_color.lstrip("#")
        r, g, b = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
        lum = 0.2126 * r + 0.7152 * g + 0.0722 * b
        return "#16171a" if lum > 0.6 else "#ffffff"
    except (ValueError, AttributeError):
        return "#ffffff"


def layout(req, title, body, actions=""):
    u = req.user
    ctx = req.dept_ctx or perms.primary_dept(u)
    accent = ctx["color"] if ctx else "#0061fe"
    company = db.setting("company_name", "M Company")
    unread = db.q1("SELECT COUNT(*) c FROM notifications WHERE user_id=? AND is_read=0", (u["id"],))["c"]
    langs = "".join(
        f'<button name="lang" value="{k}" class="{"on" if req.lang == k else ""}">{k.upper()}</button>' for k in LANG_NAMES)
    ctx_html = ""
    if req.dept_ctx:
        logo = req.dept_ctx["logo"]
        ctx_html = (f'<div class="ctx"><span class="plate"><img src="{esc(asset("logos/" + os.path.basename(logo)))}" alt=""></span><div><small>{esc(t(req, "ctx.subdomain"))}</small>'
                    f'<code>{esc(req.dept_ctx["subdomain"])}.{esc(db.setting("base_domain", "localhost"))}</code></div>'
                    f'<a href="{esc(main_url(req, "/"))}" title="{esc(t(req, "ctx.all"))}">×</a></div>')
    return f"""<!doctype html>
<html lang="{esc(req.lang)}"{theme_html_attr(req)}><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
{theme_meta(req)}<meta name="robots" content="noindex,nofollow">
<meta name="theme-color" content="{esc(accent)}">
<title>{esc(title)} · MOS</title>
{ICON_LINKS}
<link rel="stylesheet" href="{asset("style.css")}">
<style>:root{{--accent:{esc(accent)};--on-accent:{on_accent(accent)}}}</style>
<script src="{asset("app.js")}" defer></script></head>
<body>
<a class="skip" href="#main">{esc(t(req, "a11y.skip"))}</a>
<aside class="side" id="side">
  <div class="brandrow"><a class="brand" href="{esc(main_url(req, "/"))}" aria-label="MOS">{wordmark()}<span class="ver">2.0</span></a>
  <button class="burger" type="button" data-toggle="side" aria-label="{esc(t(req, "a11y.menu"))}" aria-expanded="false">☰</button></div>
  {ctx_html}
  <nav aria-label="{esc(t(req, "a11y.menu"))}">{nav(req)}</nav>
  <div class="side-tools"><form method="post" action="/lang" class="langs">{csrf_input(req)}<input type="hidden" name="next" value="{esc(req.path)}">{langs}</form>{theme_button(req)}</div>
</aside>
<main id="main">
  <header class="top">
    <div class="sw"></div>
    <div class="tr">
      {lang_menu(req)}
      {theme_button(req)}
      <a class="bell" href="{esc(link(req, "/notifications"))}" aria-label="{esc(t(req, "nav.notifications"))}">{icon("bell")}{f"<b>{unread}</b>" if unread else ""}</a>
      {user_menu(req)}
    </div>
  </header>
  <div class="page">
    <div class="ph"><div><h1>{esc(title)}</h1>{subtitle(req)}</div><div class="acts">{actions}</div></div>
    {flash(req)}
    {body}
  </div>
</main>
{bottom_nav(req)}
</body></html>"""


def lang_menu(req):
    """Til: faqat joriy til ko'rinadi (masalan EN ▾), bosilganda qolganlari ochiladi."""
    names = {"uz": "O'zbekcha", "ru": "Русский", "en": "English"}
    items = "".join(
        f'<button name="lang" value="{k}" class="lm-item{" on" if req.lang == k else ""}"><b>{k.upper()}</b><span>{names.get(k, k)}</span>'
        f'{"<i>✓</i>" if req.lang == k else ""}</button>' for k in LANG_NAMES)
    return (f'<details class="kmenu lmenu"><summary aria-label="Language">{esc(req.lang.upper())}<svg width="12" height="12" viewBox="0 0 24 24" '
            f'fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="M6 9l6 6 6-6"/></svg></summary>'
            f'<div class="kmenu-pop lm-pop"><form method="post" action="/lang">{csrf_input(req)}'
            f'<input type="hidden" name="next" value="{esc(req.path)}">{items}</form></div></details>')


def user_menu(req):
    """Yuqori o'ngdagi ⋮ menyu: kim kirgan + Profil + Chiqish."""
    from . import files
    u = req.user
    ini = "".join(p[:1] for p in u["full_name"].split()[:2]).upper() or "?"
    av = (f'<img src="/users/{u["id"]}/avatar?v={esc(u["avatar"][:8])}" alt="">' if u["avatar"] and files.avatar_ok(u["avatar"])
          else f'<span>{esc(ini)}</span>')
    return (f'<details class="kmenu umenu"><summary aria-label="{esc(t(req, "me.title"))}"><i></i><i></i><i></i></summary>'
            f'<div class="kmenu-pop um-pop">'
            f'<div class="um-head"><div class="um-av">{av}</div><div class="um-id"><b>{esc(u["full_name"])}</b>'
            f'<small>{esc(role_label(req, u["role"], u))}</small></div></div>'
            f'<a class="um-item" href="/me"><span class="um-ic">{icon("user", 17)}</span>{esc(t(req, "me.title"))}</a>'
            f'<form method="post" action="/logout">{csrf_input(req)}<button class="um-item um-out"><span class="um-ic">{icon("logout", 17)}</span>'
            f'{esc(t(req, "nav.logout"))}</button></form></div></details>')


def flash(req):
    msg = req.query.get("ok")
    err = req.query.get("err")
    out = ""
    if msg:
        out += f'<div class="flash ok">{esc(t(req, msg))}</div>'
    if err:
        out += f'<div class="flash err">{esc(t(req, err))}</div>'
    return out


def site_name():
    # Eski .env dagi "M Company OS" nomi e'tiborga olinmaydi (MOS 2.0: nom doimiy - MOS)
    return config.SITE_NAME if config.SITE_NAME and config.SITE_NAME not in ("M Company OS", "M OS") else "MOS"


_OG_LOCALE = {"uz": "uz_UZ", "ru": "ru_RU", "en": "en_US"}


def seo_head(req, title, seo):
    """SEO teglari. seo=None - sahifa indekslanmaydi (ichki sahifalar, xatolar).
    seo={"path": "/register", "description": "..."} - ochiq sahifa: canonical, hreflang, Open Graph, Twitter, JSON-LD."""
    if not seo:
        return '<meta name="robots" content="noindex,nofollow">'
    site = site_url(req)
    name = site_name()
    desc = seo.get("description") or config.SITE_DESCRIPTION or t(req, "seo.description")
    path = seo["path"]

    def url(lang):
        return f"{site}{path}" + ("" if lang == "uz" else f"?lang={lang}")
    canon = url(req.lang if req.lang in LANGS else "uz")
    img = config.SITE_IMAGE if config.SITE_IMAGE.startswith("http") else site + config.SITE_IMAGE
    alts = "".join(f'<link rel="alternate" hreflang="{k}" href="{esc(url(k))}">' for k in LANGS)
    alts += f'<link rel="alternate" hreflang="x-default" href="{esc(url("uz"))}">'
    og_alt = "".join(f'<meta property="og:locale:alternate" content="{_OG_LOCALE[k]}">' for k in LANGS if k != req.lang)
    ld = json.dumps({"@context": "https://schema.org", "@type": "WebPage", "name": f"{title} · {name}", "url": canon,
                     "description": desc, "inLanguage": req.lang,
                     "isPartOf": {"@type": "WebSite", "name": name, "url": site + "/"},
                     "publisher": {"@type": "Organization", "name": db.setting("company_name", "M Company"), "url": site + "/", "logo": img}},
                    ensure_ascii=False).replace("</", "<\\/")
    return f"""<meta name="description" content="{esc(desc)}">
<meta name="robots" content="index,follow,max-image-preview:large">
<link rel="canonical" href="{esc(canon)}">{alts}
<meta property="og:type" content="website"><meta property="og:site_name" content="{esc(name)}">
<meta property="og:title" content="{esc(title)} · {esc(name)}"><meta property="og:description" content="{esc(desc)}">
<meta property="og:url" content="{esc(canon)}"><meta property="og:image" content="{esc(img)}">
<meta property="og:locale" content="{_OG_LOCALE.get(req.lang, "uz_UZ")}">{og_alt}
<meta name="twitter:card" content="summary_large_image"><meta name="twitter:title" content="{esc(title)} · {esc(name)}">
<meta name="twitter:description" content="{esc(desc)}"><meta name="twitter:image" content="{esc(img)}">
<script type="application/ld+json">{ld}</script>"""


ICON_LINKS = ('<link rel="icon" type="image/png" sizes="64x64" href="/static/brand/mos-icon-64.png">'
              '<link rel="apple-touch-icon" href="/static/brand/mos-icon-180.png">'
              '<link rel="manifest" href="/manifest.webmanifest">')


def wordmark(cls=""):
    """MOS logotipi: qorong'u va yorug' fon uchun alohida rasm (CSS mavzuga qarab bittasini ko'rsatadi)."""
    return (f'<span class="wm {cls}"><img class="wm-d" src="/static/brand/mos-wordmark-on-dark.png" alt="MOS" width="86" height="32">'
            f'<img class="wm-l" src="/static/brand/mos-wordmark-on-light.png" alt="MOS" width="86" height="32"></span>')


def bare(req, title, body, seo=None, body_cls="bare", floating_theme=True):
    return f"""<!doctype html><html lang="{esc(req.lang)}"{theme_html_attr(req)}><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover"><title>{esc(title)} · {esc(site_name())}</title>
{theme_meta(req)}<meta name="theme-color" content="#0061fe">
{seo_head(req, title, seo)}
{ICON_LINKS}
<link rel="stylesheet" href="{asset("style.css")}"><script src="{asset("app.js")}" defer></script></head>
<body class="{esc(body_cls)}">{theme_button(req, "themebtn floating") if floating_theme else ""}{body}</body></html>"""


def lang_links(req, path="/login"):
    from .web import qs
    return "".join(f'<a href="{esc(path)}?{qs(lang=k, next=req.query.get("next"))}" hreflang="{k}" class="{"on" if req.lang == k else ""}">'
                   f'{k.upper()}</a>' for k in LANGS)


def principles(req, compact=False):
    """Kirish sahifasining o'ng paneli (telefonda - tepada, qisqa): MOS tamoyillari va Forobiy iqtibosi."""
    quote = (f'<figure class="ap-quote"><blockquote>{esc(t(req, "auth.quote"))}</blockquote>'
             f'<figcaption>{esc(t(req, "auth.quote_src"))}</figcaption></figure>')
    pillars = "".join(f'<li><b>{esc(t(req, f"auth.p{i}"))}</b><span>{esc(t(req, f"auth.p{i}_t"))}</span></li>' for i in (1, 2, 3))
    return (f'<aside class="auth-side"><div class="ap-in"><h2 class="ap-head">{esc(t(req, "auth.headline"))}</h2>{quote}'
            f'<ul class="ap-pillars">{pillars}</ul><p class="ap-foot">{esc(t(req, "auth.footer_line"))}</p></div></aside>')


def auth_page(req, title, card_html, side=True, seo=None, wide=False):
    """MOS kirish oqimi sahifalari (kirish, Telegram tasdig'i, xush kelibsiz, onboarding): chapda karta, o'ngda tamoyillar."""
    top = (f'<header class="auth-top">{wordmark()}<div class="auth-tools"><nav class="auth-langs">{lang_links(req, req.path)}</nav>'
           f'{theme_button(req)}</div></header>')
    foot = f'<p class="auth-foot">{esc(t(req, "auth.staff_only"))}</p>'
    body = (f'<div class="auth{" no-side" if not side else ""}"><section class="auth-main">{top}'
            f'<div class="auth-card{" wide" if wide else ""}">{card_html}</div>{foot}</section>'
            f'{principles(req) if side else ""}</div>')
    return bare(req, title, body, seo=seo, body_cls="bare authb", floating_theme=False)


def form_depts(selected=(), staffing=False, scope=None):
    """Formadagi bo'lim ro'yxati: Messenger'dagidek. Yashirin (is_hidden) bo'limlar chiqmaydi;
    HR/M Academy a'zosiz bo'lsa chiqmaydi. staffing=True (a'zo qo'shish) - a'zosiz birlashtirilganlar ham chiqadi
    (shunda unga birinchi xodim qo'shsa bo'ladi). Avval tanlangan bo'lim (selected) baribir ko'rinadi."""
    from . import dept_cards
    sel = set(selected or ())
    out = []
    for d in db.q("SELECT * FROM departments WHERE is_active=1 ORDER BY name"):
        if scope is not None and d["id"] not in scope and d["id"] not in sel:
            continue
        if d["id"] in sel:
            out.append(d)
            continue
        if d["is_hidden"]:
            continue
        if not staffing:
            n = db.q1("""SELECT COUNT(*) c FROM memberships m JOIN users x ON x.id=m.user_id
                         WHERE m.department_id=? AND x.is_active=1""", (d["id"],))["c"]
            if not dept_cards.listed(d, n):
                continue
        out.append(d)
    out.sort(key=dept_cards.sort_key)       # Messenger'dagidek ketma-ketlik
    return out


def pick_grid(field, rows, chosen, color=True):
    """Bo'lim / startap tanlash: logotipli dumaloq belgilar (logotip bo'lmasa - bosh harf).
    Bo'limlardan faqat Messenger'da ko'rinadiganlari chiqadi (yashirin, HR/Academy a'zosiz - yo'q)."""
    from . import dept_cards
    if field == "dept":
        rows = sorted(rows, key=dept_cards.sort_key)      # Messenger'dagidek ketma-ketlik
    out = []
    for r in rows:
        keys = r.keys()
        if "code" in keys and field == "dept":
            d = db.q1("SELECT * FROM departments WHERE id=?", (r["id"],))
            n = db.q1("""SELECT COUNT(*) c FROM memberships m JOIN users x ON x.id=m.user_id
                         WHERE m.department_id=? AND x.is_active=1""", (r["id"],))["c"]
            if not d or d["is_hidden"] or not d["is_active"] or not dept_cards.listed(d, n):
                if r["id"] not in chosen:          # avval tanlangan bo'lsa - yo'qolib qolmasin
                    continue
        c = r["color"] if color and "color" in keys and r["color"] else "var(--ink2)"
        logo = r["logo"] if "logo" in keys and r["logo"] and logo_exists(r["logo"]) else None
        cls = " logo" if logo else ""
        ic = ("ic-%s.png" % r["code"]) if "code" in keys and r["code"] else ""
        if ic and logo_exists(ic):
            face, cls = f'<img src="{asset("logos/" + ic)}" alt="">', " logo full"     # brend dumaloq belgisi - butun doira
        elif (("code" in keys and r["code"] == "falco") or (logo or "") in ("falco.png", "m-falco.png")) and logo_exists("m-falco-icon.png"):
            face, cls = f'<img src="{asset("logos/m-falco-icon.png")}" alt="">', " logo full"
        else:
            face = logo_img(logo, r["name"]) if logo else esc(r["name"][:1].upper())
        out.append(f'<label class="pick" title="{esc(r["name"])}"><input type="checkbox" name="{esc(field)}" value="{r["id"]}"'
                   f'{" checked" if r["id"] in chosen else ""}><span class="pick-av{cls}" style="--c:{esc(c)}">{face}</span>'
                   f'<small>{esc(r["name"])}</small></label>')
    return f'<div class="pick-grid">{"".join(out)}</div>'


def card(title, body, extra="", cls=""):
    h = f'<div class="ch"><h2>{esc(title)}</h2>{extra}</div>' if title else ""
    return f'<section class="card{" " + cls if cls else ""}">{h}{body}</section>'


def stat(label, value, sub=""):
    return f'<div class="stat"><small>{esc(label)}</small><b>{value}</b>{f"<span>{esc(sub)}</span>" if sub else ""}</div>'


def table(headers, rows, cls=""):
    if not rows:
        return ""
    th = "".join(f"<th>{esc(h)}</th>" for h in headers)
    # Telefonda har bir qator kartaga aylanadi: data-label - ustun nomi (CSS shuni ko'rsatadi)
    card = cls not in ("kv", "matrix") and any(headers)
    lbl = [f' data-label="{esc(h)}"' if card and h else "" for h in headers] + [""] * 20
    trs = "".join("<tr>" + "".join(f"<td{lbl[i]}>{c}</td>" for i, c in enumerate(r)) + "</tr>" for r in rows)
    cls2 = (cls + " mcards").strip() if card else cls
    return f'<div class="tw"><table class="{cls2}"><thead><tr>{th}</tr></thead><tbody>{trs}</tbody></table></div>'


def field(label, inner, hint=""):
    return f'<label class="fld"><span>{esc(label)}</span>{inner}{f"<em>{esc(hint)}</em>" if hint else ""}</label>'
