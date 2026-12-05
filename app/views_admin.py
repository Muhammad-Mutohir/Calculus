"""Admin panel: AuditLog, Tarjimalar, Sozlamalar."""
import json
import re

from . import config, db, i18n, perms, ui
from .i18n import t
from .perms import require
from .web import Redirect, esc, qs, route, safe_url


@route("/admin/audit")
def audit(req):
    require(perms.can_admin_panel(req.user))
    entity = req.query.get("entity", "")
    page = max(1, int(req.query.get("page", "1") or 1)) if req.query.get("page", "1").isdigit() else 1
    where, args = "1=1", []
    if entity:
        where, args = "a.entity=?", [entity]
    per = 50
    rows = db.q(f"""SELECT a.*, u.full_name FROM audit_log a LEFT JOIN users u ON u.id=a.actor_id WHERE {where}
                    ORDER BY a.id DESC LIMIT ? OFFSET ?""", (*args, per, (page - 1) * per))
    total = db.q1(f"SELECT COUNT(*) c FROM audit_log a WHERE {where}", args)["c"]
    ents = [r["entity"] for r in db.q("SELECT DISTINCT entity FROM audit_log ORDER BY entity")]

    def diff(b, a):
        b = json.loads(b) if b else {}
        a = json.loads(a) if a else {}
        out = []
        for k in sorted(set(b) | set(a)):
            if k in ("updated_at", "created_at"):
                continue
            if b.get(k) != a.get(k):
                out.append(f'<div><code>{esc(k)}</code>: <s>{esc(b.get(k))}</s> → <b>{esc(a.get(k))}</b></div>')
        return "".join(out[:12]) or "—"

    tbl = ui.table([t(req, "audit.when"), t(req, "audit.actor"), t(req, "audit.entity"), t(req, "audit.changes")],
                   [[esc(r["created_at"]), esc(r["full_name"] or "—"), f'{esc(r["entity"])} #{r["entity_id"]}',
                     f'<div class="diff">{diff(r["before_json"], r["after_json"])}</div>'] for r in rows])
    filt = (f'<form class="filters" method="get"><select name="entity" data-autosubmit>'
            f'{ui.opt_list([("", t(req, "common.all"))] + [(e, e) for e in ents], entity)}</select></form>')
    pages = (total + per - 1) // per
    pager = '<div class="pager">' + "".join(
        f'<a class="{"on" if p == page else ""}" href="/admin/audit?{qs(entity=entity, page=p)}">{p}</a>' for p in range(1, min(pages, 30) + 1)) + "</div>"
    return ui.layout(req, t(req, "nav.audit"), filt + ui.card("", (tbl or ui.empty(req)) + pager))


@route("/admin/translations", methods=("GET", "POST"))
def translations(req):
    require(perms.can_admin_panel(req.user))
    if req.method == "POST":
        key = req.f("key")
        if key and re.fullmatch(r"[a-z0-9_.]{2,80}", key):
            before = db.row_dict(db.q1("SELECT * FROM translations WHERE key=?", (key,)))
            data = {"key": key, "uz": req.f("uz"), "ru": req.f("ru"), "en": req.f("en")}
            db.ex("INSERT INTO translations(key, uz, ru, en, is_custom) VALUES (?,?,?,?,1) ON CONFLICT(key) DO UPDATE SET uz=excluded.uz, ru=excluded.ru, en=excluded.en, is_custom=1",
                  (data["key"], data["uz"], data["ru"], data["en"]))
            db.audit(req.user["id"], "Translation", None, before, data)
            i18n.reload()
        raise Redirect("/admin/translations?" + qs(q=req.f("q"), ok="common.saved"))
    search = req.query.get("q", "")
    rows = db.q("SELECT * FROM translations WHERE key LIKE ? OR uz LIKE ? OR ru LIKE ? OR en LIKE ? ORDER BY key",
                tuple([f"%{search}%"] * 4))
    c = ui.csrf_input(req)
    items = "".join(
        f'<form method="post" class="trow">{c}<input type="hidden" name="q" value="{esc(search)}"><input type="hidden" name="key" value="{esc(r["key"])}">'
        f'<code>{esc(r["key"])}</code><input name="uz" value="{esc(r["uz"])}"><input name="ru" value="{esc(r["ru"])}"><input name="en" value="{esc(r["en"])}">'
        f'<button class="btn sm ghost">{esc(t(req, "common.save"))}</button></form>' for r in rows)
    head = f'<div class="trow th"><b>Key</b><b>UZ</b><b>RU</b><b>EN</b><span></span></div>'
    add = (f'<form method="post" class="trow add">{c}<input name="key" placeholder="new.key" required><input name="uz" placeholder="UZ">'
           f'<input name="ru" placeholder="RU"><input name="en" placeholder="EN"><button class="btn sm">+</button></form>')
    filt = f'<form class="filters" method="get"><input name="q" value="{esc(search)}" placeholder="{esc(t(req, "common.search"))}"><button class="btn sm ghost">{esc(t(req, "common.search"))}</button></form>'
    return ui.layout(req, t(req, "nav.translations"), filt + ui.card(f'{len(rows)}', head + items + add))


_HOST_RX = r"([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,24}"
_TIME_RX = r"([01]\d|2[0-3]):[0-5]\d"
# Sozlama qiymatlari tekshiruvi: noto'g'ri qiymat (masalan cookie_domain ga ";" yoki yangi qator) sarlavhalarga tushmasin
_SETTING_RULES = {
    "secure_cookies": r"[01]", "use_subdomains": r"[01]", "allow_registration": r"[01]",
    "session_hours": r"([1-9]|[1-6]\d|7[0-2])",
    "base_domain": "(" + _HOST_RX + "|localhost)?", "main_host": "(" + _HOST_RX + "|localhost)?", "cookie_domain": r"(\.?" + _HOST_RX + ")?",
    "work_start": _TIME_RX, "work_end": _TIME_RX, "reminder_time": _TIME_RX, "late_grace_min": r"\d{1,3}", "month_hours": r"([1-9]\d|[1-6]\d\d|7[0-3]\d|74[0-4])",
    "approval_threshold": r"\d{4,13}", "discount_limit_pct": r"\d{1,2}(\.\d)?", "margin_min_project": r"\d{1,2}", "margin_min_retainer": r"\d{1,2}",
    "payroll_max_pct": r"\d{1,2}", "reserve_months": r"\d{1,2}", "close_day": r"([1-9]|1\d|2[0-8])", "revenue_target_usd": r"\d{3,9}",
    "usd_rate": r"\d{3,6}", "recurring_target_pct": r"\d{1,2}", "churn_target_pct": r"\d{1,2}(\.\d)?", "kpi_floor_pct": r"\d{1,3}",
    "kpi_cap_pct": r"\d{2,3}", "telegram_bot_token": r"(\d{5,12}:[A-Za-z0-9_-]{30,60})?",
    "max_departments_per_user": r"[1-9]", "default_lang": r"uz|ru|en", "founder_email": r"([^@\s;,]+@[^@\s;,]+\.[a-z]{2,24})?",
    "device_approval": r"off|linked|required", "morning_time": _TIME_RX, "friday_time": _TIME_RX, "recognition_deadline": _TIME_RX,
    "morning_days": r"[1-7](,[1-7]){0,6}", "work_days": r"[1-7](,[1-7]){0,6}", "rules_version": r"[0-9A-Za-z.\-]{1,20}",
    "timezone": r"[A-Za-z_]+(/[A-Za-z_+\-0-9]+){0,2}|(UTC|GMT)?[+-]\d{1,2}(:?\d{2})?|UTC|GMT",
}


# Maxfiy sozlamalar: audit jurnaliga yozilmaydi (jurnal zaxira nusxaga ham tushadi)
_SECRET_SETTINGS = {"telegram_bot_token"}


def setting_valid(key, val):
    if any(ch in val for ch in "\r\n\x00") or len(val) > 2000:
        return False
    if key in ("company_channel_url", "general_channel_url"):
        return safe_url(val) is not None or val == ""
    rule = _SETTING_RULES.get(key)
    return re.fullmatch(rule, val.lower() if key in ("base_domain", "main_host", "cookie_domain") else val) is not None if rule else True


@route("/admin/settings", methods=("GET", "POST"))
def settings(req):
    require(perms.can_admin_panel(req.user))
    if req.method == "POST":
        bad = []
        for r in db.q("SELECT * FROM settings"):
            k = "s_" + r["key"]
            if k in req.form and config.setting_override(r["key"]) is None:
                val = req.form[k].strip()
                if r["key"] in _SECRET_SETTINGS and not val:
                    # Maxfiy qiymat sahifada ko'rsatilmaydi: bo'sh maydon = o'zgarishsiz, o'chirish - alohida belgi bilan
                    if not req.form.get("clear_" + r["key"]):
                        continue
                if val != r["value"]:
                    if not setting_valid(r["key"], val):
                        bad.append(r["key"])
                        continue
                    db.ex("UPDATE settings SET value=? WHERE key=?", (val, r["key"]))
                    secret = r["key"] in _SECRET_SETTINGS
                    db.audit(req.user["id"], "Settings", None, {"key": r["key"], "value": "***" if secret else r["value"]},
                             {"key": r["key"], "value": ("***" if val else "") if secret else val})
        nk = req.f("new_key")
        if nk:
            if re.fullmatch(r"[a-z][a-z0-9_]{1,40}", nk) and setting_valid(nk, req.f("new_value")):
                db.ex("INSERT OR IGNORE INTO settings(key, value, description) VALUES (?,?,?)", (nk, req.f("new_value")[:2000], req.f("new_desc")[:300]))
                db.audit(req.user["id"], "Settings", None, None, {"key": nk, "value": req.f("new_value")})
            else:
                bad.append(nk)
        if bad:
            raise Redirect("/admin/settings?" + qs(err="settings.err_value", bad=",".join(bad)[:200]))
        raise Redirect("/admin/settings?ok=common.saved")
    rows = db.q("SELECT * FROM settings ORDER BY key")
    def fld(r):
        forced = config.setting_override(r["key"])
        if forced is not None:  # .env dagi MOS_SET_<KALIT> ustun turadi
            return ui.field(r["key"], f'<input value="{esc(forced)}" disabled>',
                            f'{r["description"]} · {t(req, "settings.env_locked", var=config.SETTING_PREFIX + r["key"].upper())}')
        if r["key"] in _SECRET_SETTINGS:
            ph = "•••••••• (saqlangan)" if r["value"] else ""
            clear = (f'<label class="chk"><input type="checkbox" name="clear_{esc(r["key"])}" value="1"> o\'chirish</label>'
                     if r["value"] else "")
            return ui.field(r["key"], f'<input name="s_{esc(r["key"])}" type="password" autocomplete="off" placeholder="{esc(ph)}">{clear}',
                            r["description"])
        return ui.field(r["key"], f'<input name="s_{esc(r["key"])}" value="{esc(r["value"])}">', r["description"])
    fields = "".join(fld(r) for r in rows)
    form = (f'<form method="post" class="card form">{ui.csrf_input(req)}<div class="g2">{fields}</div>'
            f'<h3>{esc(t(req, "settings.add"))}</h3><div class="g3">'
            f'{ui.field("key", "<input name=new_key>")}{ui.field("value", "<input name=new_value>")}{ui.field(t(req, "common.description"), "<input name=new_desc>")}</div>'
            f'<button class="btn">{esc(t(req, "common.save"))}</button></form>')
    return ui.layout(req, t(req, "nav.settings"), form)
