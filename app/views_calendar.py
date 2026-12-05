"""Kalendar: asoschi, rahbariyat, admin va bo'lim boshliqlari kunni belgilab, izoh yoki topshiriq yozadi. Xodimlar faqat ko'radi.

Kim ko'radi (audience):
  company - butun kompaniya
  chosen  - tanlangan bo'limlar va startaplar (calendar_targets)
  private - faqat belgilagan odamning o'zi
Takrorlanish: har oy yoki har yili (masalan tug'ilgan kun, bayram).
O'tib ketgan kunlarni faqat asoschi va rahbarlar (admin, rahbariyat) belgilaydi; boshliqlar - bugundan boshlab."""
import calendar as _cal
import json
import re
from datetime import date, timedelta
from urllib.parse import urlsplit

from . import db, files, ledger, perms, ui
from .i18n import t
from .perms import require
from .views_files import attachments_html, upload_fields
from .web import HTTPError, Redirect, esc, link, qs, route, safe_int, valid_date

KINDS = ("important", "task", "meeting", "holiday")
AUDIENCES = ("company", "chosen", "private")
RECURRENCES = ("none", "weekly", "monthly", "quarterly", "yearly")
AUD_ICON = {"company": "🌐", "chosen": "👥", "private": "🔒"}
EVENT_NOTIFY = ("off", "0", "1", "7")  # eslatma: necha kun oldin
_TIME_RX = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
_MONTH_RX = re.compile(r"^(\d{4})-(\d{2})$")


def _lang(user_id):
    r = db.q1("SELECT lang FROM users WHERE id=?", (user_id,))
    return (r["lang"] if r else None) or "uz"


def _get_event(eid):
    e = db.q1("SELECT * FROM calendar_events WHERE id=?", (eid,))
    if not e:
        raise HTTPError(404)
    return e


def _parse_month(v):
    """'2026-11' -> (2026, 11). Noto'g'ri bo'lsa joriy oy."""
    m = _MONTH_RX.match(v or "")
    if m:
        y, mo = int(m.group(1)), int(m.group(2))
        if 1900 <= y <= 2200 and 1 <= mo <= 12:
            return y, mo
    d = date.fromisoformat(db.today())
    return d.year, d.month


def _shift(y, m, delta):
    m += delta
    while m < 1:
        y, m = y - 1, m + 12
    while m > 12:
        y, m = y + 1, m - 12
    return y, m


def _month_title(req, y, m):
    return f'{t(req, "cal.m%d" % m)}, {y}'


# =====================================================================
#  TAKRORLANISH VA KO'RINISH
# =====================================================================
def occurrences(e, start, end):
    """Belgi [start, end] oralig'ida qaysi sanalarga tushadi (takrorlanishi bilan). 31-kun bo'lmagan oyda - oyning oxirgi kuni."""
    base = date.fromisoformat(e["event_date"])
    s, en = date.fromisoformat(start), date.fromisoformat(end)
    rec = e["recurrence"]
    out = []
    if rec == "weekly":
        d = base + timedelta(days=max(0, (s - base).days) // 7 * 7)
        while d <= en:
            if d >= s and d >= base:
                out.append(d.isoformat())
            d += timedelta(days=7)
    elif rec == "quarterly":
        y, m = s.year, s.month
        while (y, m) <= (en.year, en.month):
            if (m - base.month) % 3 == 0:
                d = date(y, m, min(base.day, _cal.monthrange(y, m)[1]))
                if base <= d and s <= d <= en:
                    out.append(d.isoformat())
            y, m = _shift(y, m, 1)
    elif rec == "monthly":
        y, m = s.year, s.month
        while (y, m) <= (en.year, en.month):
            d = date(y, m, min(base.day, _cal.monthrange(y, m)[1]))
            if base <= d and s <= d <= en:
                out.append(d.isoformat())
            y, m = _shift(y, m, 1)
    elif rec == "yearly":
        for y in range(s.year, en.year + 1):
            d = date(y, base.month, min(base.day, _cal.monthrange(y, base.month)[1]))
            if base <= d and s <= d <= en:
                out.append(d.isoformat())
    elif start <= e["event_date"] <= end:
        out.append(e["event_date"])
    return out


def _targets_map(rows):
    """{belgi id: (bo'limlar, startaplar)} - bitta so'rov bilan."""
    m = {r["id"]: (set(), set()) for r in rows}
    for r in rows:
        if r["department_id"]:
            m[r["id"]][0].add(r["department_id"])
    if m:
        ids = ",".join(str(int(i)) for i in m)
        for x in db.q(f"SELECT * FROM calendar_targets WHERE event_id IN ({ids})"):
            if x["department_id"]:
                m[x["event_id"]][0].add(x["department_id"])
            if x["venture_id"]:
                m[x["event_id"]][1].add(x["venture_id"])
    return m


def _matches(e, targets, flt):
    """Filtr: hammasi | bo'limlarga belgilanganlar (yoki bitta bo'lim) | startaplarga (yoki bitta startap)."""
    kind, val = flt
    if kind == "all":
        return True
    if e["audience"] == "company":
        return True          # kompaniya ritmi (Kengash, oy yopilishi) bo'lim filtrida ham ko'rinadi
    if e["audience"] != "chosen":
        return False
    ids = targets[0] if kind == "d" else targets[1]
    return val in ids if val else bool(ids)


def _events(u, start, end, flt=("all", None), deadlines=True):
    """[(sana, belgi, targets)] - foydalanuvchi ko'ra oladigan barcha belgilar, takrorlanganlari bilan."""
    rows = db.q("""SELECT e.*, c.full_name cname FROM calendar_events e LEFT JOIN users c ON c.id=e.creator_id
                   WHERE e.event_date <= ? AND (e.recurrence != 'none' OR e.event_date >= ?) ORDER BY e.event_date, e.id""",
                (end, start))
    tmap = _targets_map(rows)
    out = []
    fid = ledger.founder_user_id()
    for e in rows:
        tg = tmap[e["id"]]
        if (deadlines and fid and e["audience"] == "private" and e["creator_id"] == fid and u["id"] != fid
                and e["start_time"] and flt[0] == "all"):
            # Asoschining shaxsiy tadbiri boshqalarga faqat "Band" (sarlavhasiz) bo'lib ko'rinadi
            for d in occurrences(e, start, end):
                out.append((d, _busy(e, d, t(u["lang"] or "uz", "cal.busy")), (set(), set())))
            continue
        if not perms.can_view_event(u, e, tg) or not _matches(e, tg, flt):
            continue
        for d in occurrences(e, start, end):
            out.append((d, e, tg))
    if deadlines:
        out += _task_deadlines(u, start, end, flt)
    out.sort(key=lambda x: (x[0], x[1]["start_time"] or "99", x[1]["id"] or 0))
    return out


def _busy(e, d, title):
    return {"id": None, "href": "/calendar/day?date=" + d, "title": title, "busy": True, "description": "", "kind": "busy",
            "audience": "task", "recurrence": "none", "track_attendance": 0, "cname": "",
            "start_time": e["start_time"], "end_time": e["end_time"], "event_date": d, "has_due": False}


def _task_deadlines(u, start, end, flt):
    """Vazifalar kalendarda avtomatik (faqat ko'rish uchun, bosilsa vazifa ochiladi):
    muddati bor - muddat kunida, muddatsiz - qo'shilgan kunida. Bajarilgan va arxivdagilar chiqmaydi."""
    kind, val = flt
    rows = db.q("""SELECT * FROM (SELECT t.*, a.full_name aname,
                          COALESCE(NULLIF(t.due_date, ''), substr(t.created_at, 1, 10)) cal_date
                     FROM tasks t LEFT JOIN users a ON a.id=t.assignee_id
                    WHERE t.status != 'done' AND t.archived_at IS NULL)
                   WHERE cal_date BETWEEN ? AND ? ORDER BY cal_date, id""", (start, end))
    out = []
    for r in rows:
        if kind == "d" and val and r["department_id"] != val or kind == "v" and (not r["venture_id"] or val and r["venture_id"] != val):
            continue
        if not perms.can_view_task(u, r):
            continue
        e = {"id": None, "href": f"/tasks/{r['id']}", "title": r["title"], "description": "", "kind": "deadline",
             "audience": "task", "recurrence": "none", "track_attendance": 0, "cname": r["aname"] or "",
             "start_time": "", "end_time": "", "event_date": r["cal_date"], "has_due": bool(r["due_date"])}
        out.append((r["cal_date"], e, (set(), set())))
    if kind == "v":
        return out                                   # loyiha doskalari startapga bog'lanmaydi
    boards = db.q("SELECT * FROM boards WHERE deadline BETWEEN ? AND ?", (start, end))
    stages = db.q("""SELECT c.*, b.name bname, b.creator_id bcreator FROM board_columns c JOIN boards b ON b.id=c.board_id
                     WHERE c.deadline BETWEEN ? AND ? AND c.type NOT IN ('approved', 'dropped')""", (start, end))
    bcache = {}

    def seen(bid, brow):
        if bid not in bcache:
            dd = perms.board_dept_ids(brow)
            ok = perms.can_view_board(u, brow, dd) and not (kind == "d" and val and val not in dd)
            bcache[bid] = ok
        return bcache[bid]

    for b in boards:
        if seen(b["id"], b):
            e = {"id": None, "href": f"/boards/{b['id']}", "title": "📋 " + b["name"], "description": "", "kind": "deadline",
                 "audience": "task", "recurrence": "none", "track_attendance": 0, "cname": "",
                 "start_time": "", "end_time": "", "event_date": b["deadline"], "has_due": True}
            out.append((b["deadline"], e, (set(), set())))
    for c in stages:
        brow = {"id": c["board_id"], "creator_id": c["bcreator"]}
        if seen(c["board_id"], brow):
            e = {"id": None, "href": f"/boards/{c['board_id']}", "title": f"📋 {c['bname']} › {c['title']}", "description": "",
                 "kind": "deadline", "audience": "task", "recurrence": "none", "track_attendance": 0, "cname": "",
                 "start_time": "", "end_time": "", "event_date": c["deadline"], "has_due": True}
            out.append((c["deadline"], e, (set(), set())))
    return out


def ev_href(req, e):
    return link(req, e["href"]) if isinstance(e, dict) else link(req, "/calendar/%d" % e["id"])


def ev_time(e):
    """'14:00–16:00', '14:00' yoki '' (butun kun)."""
    st, en = (e["start_time"] or ""), (e["end_time"] or "")
    return f"{st}–{en}" if st and en else st


def _names():
    return ({d["id"]: d for d in db.q("SELECT * FROM departments")},
            {v["id"]: v for v in db.q("SELECT * FROM ventures")})


def _audience_html(req, e, targets, names):
    if e["audience"] == "task":
        return f'<span class="aud">{esc(e["cname"] or "—")}</span>'
    if e["audience"] == "company":
        return f'<span class="aud aud-company">🌐 {esc(t(req, "cal.aud.company"))}</span>'
    if e["audience"] == "private":
        return f'<span class="aud aud-private">🔒 {esc(t(req, "cal.only_name", name=e["cname"] or "—"))}</span>'
    depts, vens = targets
    chips = [ui.dept_chip(names[0][i]) for i in sorted(depts, key=lambda i: names[0][i]["name"] if i in names[0] else "")
             if i in names[0]]
    chips += [f'<span class="dchip vchip"><i></i>🚀 {esc(names[1][i]["name"])}</span>' for i in sorted(vens) if i in names[1]]
    return " ".join(chips) or "—"


def _audience_text(req, e, targets, names):
    if e["audience"] == "task":
        return e["cname"] or "—"
    if e["audience"] == "company":
        return t(req, "cal.aud.company")
    if e["audience"] == "private":
        return t(req, "cal.only_name", name=e["cname"] or "—")
    depts, vens = targets
    return ", ".join([names[0][i]["name"] for i in depts if i in names[0]] + [names[1][i]["name"] for i in vens if i in names[1]])


KIND_COLORS = ("#7c3aed", "#0891b2", "#db2777", "#ea580c", "#65a30d", "#0d9488", "#9333ea", "#b45309", "#4f46e5", "#be123c")


def _kinds(req):
    """Foydalanuvchi qo'shgan turlar {'c:ID': qator} - so'rov davomida bir marta o'qiladi."""
    k = getattr(req, "_kinds", None)
    if k is None:
        k = req._kinds = {f"c:{r['id']}": r for r in db.q("SELECT * FROM event_kinds ORDER BY name")}
    return k


def _kind_label(req, kind):
    if kind == "deadline":
        return t(req, "cal.kind_deadline")
    if kind == "busy":
        return t(req, "cal.busy")
    if kind in KINDS:
        return t(req, "cal.kind." + kind)
    r = _kinds(req).get(kind)
    return r["name"] if r else kind


def _kind_cls(req, kind):
    """(class, style): standart tur - CSS klass, qo'shilgan tur - o'z rangi."""
    if kind == "deadline":
        return "ck-deadline", ""
    if kind == "busy":
        return "ck-busy", ""
    if kind in KINDS:
        return f"ck-{kind}", ""
    r = _kinds(req).get(kind)
    return "ck-custom", f' style="--k:{esc(r["color"] if r else "#667085")}"'


def _kind_badge(req, kind):
    cls, style = _kind_cls(req, kind)
    return f'<span class="badge {cls}"{style}>{esc(_kind_label(req, kind))}</span>'


# Tur rangi uchun 12 ta standart rang (o'zingiz ham istalgan rangni tanlashingiz mumkin)
SWATCHES = ("#ef4444", "#f97316", "#f59e0b", "#eab308", "#84cc16", "#22c55e",
            "#14b8a6", "#06b6d4", "#3b82f6", "#6366f1", "#a855f7", "#ec4899")
_HEX_RX = re.compile(r"^#[0-9a-fA-F]{6}$")


def resolve_kind(req, text, color=None):
    """Formadagi matn -> tur kaliti. Standart tur nomi (istalgan tilda) yoki mavjud tur tanlanadi,
    yangi nom bo'lsa - yangi tur yaratiladi. Qo'shilgan turning rangi formada o'zgartiriladi. Noto'g'ri bo'lsa None."""
    color = color if color and _HEX_RX.match(color) else None
    text = " ".join((text or "").split())
    if not text or len(text) > 40:
        return None
    low = text.casefold()
    for k in KINDS:
        if low == k or low in {t(lg, "cal.kind." + k).casefold() for lg in ("uz", "ru", "en")}:
            return k
    for key, r in _kinds(req).items():
        if r["name"].casefold() == low:
            if color and color.lower() != r["color"].lower():
                db.ex("UPDATE event_kinds SET color=? WHERE id=?", (color.lower(), r["id"]))
                db.audit(req.user["id"], "EventKind", r["id"], {"color": r["color"]}, {"color": color.lower()})
                req._kinds = None
            return key
    n = db.q1("SELECT COUNT(*) n FROM event_kinds")["n"]
    kid = db.ex("INSERT INTO event_kinds(name, color, creator_id, created_at) VALUES (?,?,?,?)",
                (text, (color or KIND_COLORS[n % len(KIND_COLORS)]).lower(), req.user["id"], db.now()))
    db.audit(req.user["id"], "EventKind", kid, None, {"name": text})
    req._kinds = None
    return f"c:{kid}"


def _pill(req, e, targets, names):
    tip = f'{e["title"]} — {t(req, "cal.seen_by")}: {_audience_text(req, e, targets, names)}'
    rec = ' <b class="ev-r" aria-hidden="true">↻</b>' if e["recurrence"] != "none" else ""
    cls, style = _kind_cls(req, e["kind"])
    tm = ev_time(e)
    when = f'<span class="ev-t">{esc(e["start_time"])}</span> ' if tm else ""
    return (f'<a class="cal-ev {cls}"{style} href="{esc(ev_href(req, e))}" title="{esc((tm + " " if tm else "") + tip)}">'
            f'<span class="ev-a" aria-hidden="true">{AUD_ICON.get(e["audience"], "")}</span>{when}{esc(e["title"])}{rec}</a>')


def _can_add_on(u, iso, today):
    return perms.can_manage_calendar(u) and (iso >= today or perms.can_mark_past(u))


def _parse_filter(req):
    """?f= : '' (hammasi) | 'd' (bo'limlarga) | 'd:ID' | 'v' (startaplarga) | 'v:ID'. Subdomen bo'lsa - o'sha bo'lim."""
    u = req.user
    if req.dept_ctx is not None:
        require(perms.can_view_department(u, req.dept_ctx["id"]))
        return "d", req.dept_ctx["id"]
    f = req.query.get("f") or ""
    if not f and (req.query.get("dept") or "").isdigit():  # eski havolalar: ?dept=ID
        f = "d:" + req.query["dept"]
    kind, _, val = f.partition(":")
    if kind not in ("d", "v"):
        return "all", None
    if not val:
        return kind, None
    if kind == "d" and val.isdigit() and int(val) in perms.visible_department_ids(u):
        return "d", int(val)
    if kind == "v" and val.isdigit():
        v = db.q1("SELECT * FROM ventures WHERE id=?", (int(val),))
        if v and perms.can_view_venture(u, v):
            return "v", v["id"]
    return kind, None


def _fparam(flt):
    return "" if flt[0] == "all" else (f"{flt[0]}:{flt[1]}" if flt[1] else flt[0])


def _filter_html(req, flt, keep):
    """1-qadam: Hammasi | Bo'limlar | Startaplar. 2-qadam: tanlangan turdagi ro'yxat (faqat o'sha tur)."""
    if req.dept_ctx is not None:
        return ""
    u = req.user
    kind = flt[0]

    def href(f):
        return link(req, "/calendar?" + qs(f=f, **keep))
    seg = "".join(f'<a class="{"on" if kind == k else ""}" href="{esc(href(f))}">{esc(t(req, key))}</a>'
                  for k, f, key in (("all", "", "cal.filter_all"), ("d", "d", "cal.f_depts"), ("v", "v", "cal.f_ventures")))
    second = ""
    if kind in ("d", "v"):
        if kind == "d":
            vis = perms.visible_department_ids(u)
            rows = [d for d in db.q("SELECT * FROM departments WHERE is_active=1 ORDER BY name") if d["id"] in vis]
            all_lbl = t(req, "cal.all_depts")
        else:
            rows = [v for v in db.q("SELECT * FROM ventures ORDER BY name") if perms.can_view_venture(u, v)]
            all_lbl = t(req, "cal.all_ventures")
        cur = _fparam(flt)
        opts = f'<option value="{kind}"{" selected" if cur == kind else ""}>{esc(all_lbl)}</option>' + "".join(
            f'<option value="{kind}:{r["id"]}"{" selected" if cur == "%s:%d" % (kind, r["id"]) else ""}>{esc(r["name"])}</option>'
            for r in rows)
        hidden = "".join(f'<input type="hidden" name="{esc(k)}" value="{esc(v)}">' for k, v in keep.items() if v)
        second = (f'<form method="get" class="cal-f2">{hidden}<select name="f" data-autosubmit '
                  f'aria-label="{esc(t(req, "cal.filter"))}">{opts}</select></form>')
    return f'<div class="cal-filter"><div class="seg seg-l" role="tablist">{seg}</div>{second}</div>'


# =====================================================================
#  OY KO'RINISHI
# =====================================================================
def _event_rows(req, events, names, today, prefix=""):
    tracked = esc(t(req, "ea.tracked"))
    return [[f'<span class="due{" today" if d == today else ""}">{esc(d)}</span>',
             f'<a href="{esc(ev_href(req, e))}">{esc(e["title"])}</a>'
             + (f' <small class="ev-time">{esc(ev_time(e))}</small>' if ev_time(e) else "")
             + (f' <small class="muted">↻ {esc(t(req, "cal.rec." + e["recurrence"]))}</small>' if e["recurrence"] != "none" else "")
             + (f' <small class="muted" title="{tracked}">✓</small>' if e["track_attendance"] else ""),
             _kind_badge(req, e["kind"]), _audience_html(req, e, tg, names)]
            for d, e, tg in events if d.startswith(prefix)]


def _list_card(req, title, rows, extra=""):
    return ui.card(title, ui.table([t(req, "cal.date"), t(req, "cal.title"), t(req, "cal.kind"), t(req, "cal.seen_by")], rows)
                   or ui.empty(req, "cal.empty"), extra)


def _legend(req, events=()):
    """Standart turlar + shu sahifadagi belgilarda uchragan qo'shilgan turlar."""
    custom = sorted({e["kind"] for _, e, _ in events if e["kind"] not in KINDS and e["kind"] not in ("deadline", "busy")},
                    key=lambda k: _kind_label(req, k))
    items = []
    for k in list(KINDS) + custom:
        cls, style = _kind_cls(req, k)
        items.append(f'<span><i class="{cls}"{style}></i>{esc(_kind_label(req, k))}</span>')
    return ('<div class="cal-legend">' + "".join(items)
        + "".join(f'<span>{AUD_ICON[a]} {esc(t(req, "cal.aud." + a))}</span>' for a in AUDIENCES)
        + f'<span><i class="ck-deadline"></i>{esc(t(req, "cal.kind_deadline"))}</span>'
        + f'<span>↻ {esc(t(req, "cal.recurring"))}</span></div>')


def _q(req):
    return " ".join((req.query.get("q") or "").split())[:100]


def _search(req, events):
    """Qidiruv: sarlavha, izoh yoki tur nomida uchraganlar."""
    q = _q(req).casefold()
    if not q:
        return events
    return [x for x in events if q in x[1]["title"].casefold() or q in (x[1]["description"] or "").casefold()
            or q in _kind_label(req, x[1]["kind"]).casefold()]


def _search_box(req, flt, keep):
    hidden = {k: v for k, v in keep.items() if k != "q" and v}
    if req.dept_ctx is None and _fparam(flt):
        hidden["f"] = _fparam(flt)
    inputs = "".join(f'<input type="hidden" name="{esc(k)}" value="{esc(v)}">' for k, v in hidden.items())
    clear = ""
    if _q(req):
        clear = f'<a class="cal-sclear" href="{esc(link(req, "/calendar?" + qs(**hidden)))}" aria-label="{esc(t(req, "cal.search_clear"))}">×</a>'
    return (f'<form method="get" class="cal-search" role="search">{inputs}<span aria-hidden="true">⌕</span>'
            f'<input type="search" name="q" value="{esc(_q(req))}" maxlength="100" placeholder="{esc(t(req, "cal.search_ph"))}" '
            f'aria-label="{esc(t(req, "cal.search"))}">{clear}</form>')


def _view_toggle(req, view, flt, y, m, day=None):
    f = _fparam(flt) if req.dept_ctx is None else ""
    today = db.today()
    if day is None:
        day = today if today[:7] == f"{y:04d}-{m:02d}" else f"{y:04d}-{m:02d}-01"
    week_href = link(req, "/calendar?" + qs(view="week", day=day, f=f, q=_q(req)))
    month_href = link(req, "/calendar?" + qs(m=f"{y:04d}-{m:02d}", f=f, q=_q(req)))
    year_href = link(req, "/calendar?" + qs(view="year", y=y, f=f, q=_q(req)))
    return (f'<div class="seg seg-sm"><a class="{"on" if view == "week" else ""}" href="{esc(week_href)}">{esc(t(req, "cal.view_week"))}</a>'
            f'<a class="{"on" if view == "month" else ""}" href="{esc(month_href)}">{esc(t(req, "cal.view_month"))}</a>'
            f'<a class="{"on" if view == "year" else ""}" href="{esc(year_href)}">{esc(t(req, "cal.view_year"))}</a>'
            + (f'<a class="{"on" if view == "ledger" else ""}" href="/calendar?view=ledger">{esc(t(req, "led.tab"))}</a>'
               if ledger.is_founder(req.user) else "")
            + '</div>')


@route("/calendar")
def calendar_month(req):
    u = req.user
    flt = _parse_filter(req)
    y, m = _parse_month(req.query.get("m"))
    if req.query.get("view") == "ledger":
        # Founder Time Ledger: faqat asoschi; boshqalarga bu ko'rinish umuman yo'q (404)
        if not ledger.is_founder(u):
            raise HTTPError(404)
        from . import views_ledger
        today = date.fromisoformat(db.today())
        add = f'<a class="btn" href="{esc(link(req, "/calendar/new"))}">+ {esc(t(req, "cal.new"))}</a>' if perms.can_manage_calendar(u) else ""
        return ui.layout(req, t(req, "nav.calendar"),
                         views_ledger.render(req, _view_toggle(req, "ledger", flt, today.year, today.month)), add)
    # 2.45: standart ko'rinish - Hafta (oy sahifasiga ?m=YYYY-MM yoki "Oy" tugmasi bilan o'tiladi)
    if req.query.get("view") == "week" or (not req.query.get("view") and not req.query.get("m")):
        d = req.query.get("day") or ""      # "?d=" band: u bo'lim tanlash uchun
        return _week_view(req, date.fromisoformat(d) if valid_date(d) else date.fromisoformat(db.today()), flt)
    if req.query.get("view") == "year":
        yq = req.query.get("y") or ""
        return _year_view(req, int(yq) if yq.isdigit() and 1900 <= int(yq) <= 2200 else y, flt)
    weeks = _cal.Calendar(firstweekday=0).monthdatescalendar(y, m)
    start, end = weeks[0][0].isoformat(), weeks[-1][-1].isoformat()
    events = _search(req, _events(u, start, end, flt))
    names = _names()
    by_day = {}
    for d, e, tg in events:
        by_day.setdefault(d, []).append((e, tg))

    today = db.today()
    head = "".join(f'<div class="cal-wd">{esc(t(req, "cal.wd%d" % i))}</div>' for i in range(1, 8))
    cells = []
    for week in weeks:
        for d in week:
            iso = d.isoformat()
            cls = ["cal-day"]
            if d.month != m:
                cls.append("out")
            if iso == today:
                cls.append("today")
            if iso < today:
                cls.append("past")
            if d.weekday() >= 5:
                cls.append("we")
            evs = "".join(_pill(req, e, tg, names) for e, tg in by_day.get(iso, []))
            add = ""
            if _can_add_on(u, iso, today):
                add = (f'<a class="cal-add" href="{esc(link(req, "/calendar/new?" + qs(date=iso)))}" '
                       f'aria-label="{esc(t(req, "cal.new"))} {iso}">+</a>')
            day = (f'<a class="cal-dnum" href="{esc(link(req, "/calendar/day?" + qs(date=iso)))}" '
                   f'aria-label="{esc(t(req, "cal.day_title", date=iso))}"><span>{d.day}</span></a>')
            cells.append(f'<div class="{" ".join(cls)}"><div class="cal-dn">{day}{add}</div>{evs}</div>')
    grid = f'<div class="cal"><div class="cal-head">{head}</div><div class="cal-grid">{"".join(cells)}</div></div>'

    month_prefix = f"{y:04d}-{m:02d}"
    # Pastdagi ro'yxat: shu oy yoki butun yil (?list=year)
    year_list = req.query.get("list") == "year"
    fp = _fparam(flt) if req.dept_ctx is None else ""
    switch = "".join(
        f'<a class="{"on" if on else ""}" href="{esc(link(req, "/calendar?" + qs(m=month_prefix, f=fp, list=lv, q=_q(req))))}">{esc(lbl)}</a>'
        for on, lv, lbl in ((not year_list, "", t(req, "cal.this_month")), (year_list, "year", t(req, "cal.this_year", y=y))))
    switch = f'<div class="seg seg-sm">{switch}</div>'
    if year_list:
        lst_rows = _event_rows(req, _search(req, _events(u, f"{y:04d}-01-01", f"{y:04d}-12-31", flt)), names, today)
        lst = _list_card(req, t(req, "cal.this_year", y=y), lst_rows, switch)
    else:
        lst = _list_card(req, t(req, "cal.this_month"), _event_rows(req, events, names, today, month_prefix), switch)

    def mlink(yy, mm):
        return link(req, "/calendar?" + qs(m=f"{yy:04d}-{mm:02d}", f=_fparam(flt) if req.dept_ctx is None else "", q=_q(req)))

    py, pm = _shift(y, m, -1)
    ny, nm = _shift(y, m, 1)
    nav = ('<div class="cal-bar">' + _view_toggle(req, "month", flt, y, m) + '<div class="cal-bar-r">' +
           f'<div class="cal-nav"><a class="cal-arr" href="{esc(mlink(py, pm))}" aria-label="{esc(t(req, "cal.prev"))}">‹</a>'
           f'<b>{esc(_month_title(req, y, m))}</b>'
           f'<a class="cal-arr" href="{esc(mlink(ny, nm))}" aria-label="{esc(t(req, "cal.next"))}">›</a></div>'
           f'<a class="btn ghost sm" href="{esc(link(req, "/calendar"))}">{esc(t(req, "cal.today"))}</a>' + '</div></div>')
    add = f'<a class="btn" href="{esc(link(req, "/calendar/new"))}">+ {esc(t(req, "cal.new"))}</a>' if perms.can_manage_calendar(u) else ""
    keep = {"m": month_prefix, "q": _q(req)}
    top = f'<div class="cal-top">{_filter_html(req, flt, keep)}{_search_box(req, flt, keep)}{_legend(req, events)}</div>'
    return ui.layout(req, t(req, "nav.calendar"), nav + top + grid + lst, add)


def _week_view(req, day, flt):
    """Haftalik ko'rinish: dushanbadan yakshanbagacha 7 ustun. Avval butun kunlik belgilar, keyin vaqt bo'yicha."""
    u = req.user
    mon = day - timedelta(days=day.weekday())
    days = [mon + timedelta(days=i) for i in range(7)]
    start, end = days[0].isoformat(), days[-1].isoformat()
    events = _search(req, _events(u, start, end, flt))
    names = _names()
    today = db.today()
    by_day = {}
    for d, e, tg in events:
        by_day.setdefault(d, []).append((e, tg))
    cols = []
    for i, d in enumerate(days):
        iso = d.isoformat()
        items = ""
        for e, tg in by_day.get(iso, []):
            cls, style = _kind_cls(req, e["kind"])
            tm = ev_time(e)
            items += (f'<a class="wk-ev cal-ev {cls}"{style} href="{esc(ev_href(req, e))}" '
                      f'title="{esc(e["title"] + " — " + t(req, "cal.seen_by") + ": " + _audience_text(req, e, tg, names))}">'
                      f'<span class="wk-t">{esc(tm) if tm else esc(t(req, "cal.all_day"))}</span>'
                      f'<b>{AUD_ICON.get(e["audience"], "")} {esc(e["title"])}'
                      f'{" ↻" if e["recurrence"] != "none" else ""}</b></a>')
        add = ""
        if _can_add_on(u, iso, today):
            add = (f'<a class="cal-add" href="{esc(link(req, "/calendar/new?" + qs(date=iso)))}" '
                   f'aria-label="{esc(t(req, "cal.new"))} {iso}">+</a>')
        cls = "wk-col" + (" today" if iso == today else "") + (" past" if iso < today else "") + (" we" if d.weekday() >= 5 else "")
        cols.append(f'<section class="{cls}"><header><a href="{esc(link(req, "/calendar/day?" + qs(date=iso)))}">'
                    f'<small>{esc(t(req, "cal.wd%d" % (i + 1)))}</small><b>{d.day}</b></a>{add}</header>'
                    f'<div class="wk-list">{items or "<span class=wk-empty>—</span>"}</div></section>')
    grid = f'<div class="wkgrid">{"".join(cols)}</div>'
    f = _fparam(flt) if req.dept_ctx is None else ""

    def wlink(dd):
        return link(req, "/calendar?" + qs(view="week", day=dd.isoformat(), f=f, q=_q(req)))
    title = (f"{days[0].day} {t(req, 'cal.m%d' % days[0].month)} – {days[-1].day} {t(req, 'cal.m%d' % days[-1].month)}, {days[-1].year}")
    nav = ('<div class="cal-bar">' + _view_toggle(req, "week", flt, day.year, day.month, day.isoformat()) + '<div class="cal-bar-r">' +
           f'<div class="cal-nav"><a class="cal-arr" href="{esc(wlink(mon - timedelta(days=7)))}" aria-label="{esc(t(req, "cal.prev_week"))}">‹</a>'
           f'<b>{esc(title)}</b>'
           f'<a class="cal-arr" href="{esc(wlink(mon + timedelta(days=7)))}" aria-label="{esc(t(req, "cal.next_week"))}">›</a></div>'
           f'<a class="btn ghost sm" href="{esc(link(req, "/calendar?view=week"))}">{esc(t(req, "cal.today"))}</a>' + '</div></div>')
    add = f'<a class="btn" href="{esc(link(req, "/calendar/new"))}">+ {esc(t(req, "cal.new"))}</a>' if perms.can_manage_calendar(u) else ""
    keep = {"view": "week", "day": day.isoformat(), "q": _q(req)}
    top = f'<div class="cal-top">{_filter_html(req, flt, keep)}{_search_box(req, flt, keep)}{_legend(req, events)}</div>'
    lst = _list_card(req, t(req, "cal.this_week"), _event_rows(req, events, names, today))
    return ui.layout(req, t(req, "nav.calendar"), nav + top + grid + lst, add)


def _year_view(req, y, flt):
    """Yillik ko'rinish: 12 ta kichik oy jadvali va shu yildagi barcha belgilar."""
    u = req.user
    events = _search(req, _events(u, f"{y:04d}-01-01", f"{y:04d}-12-31", flt))
    names = _names()
    today = db.today()
    by_day = {}
    for d, e, _tg in events:
        by_day.setdefault(d, []).append(e)
    f = _fparam(flt) if req.dept_ctx is None else ""
    wd = "".join(f'<i>{esc(t(req, "cal.wd%d" % i)[:2])}</i>' for i in range(1, 8))
    months = []
    for mo in range(1, 13):
        cells, n = [], 0
        for d in _cal.Calendar(firstweekday=0).itermonthdates(y, mo):
            if d.month != mo:
                cells.append('<span class="ym-d out"></span>')
                continue
            iso = d.isoformat()
            evs = by_day.get(iso, [])
            n += len(evs)
            kcls, kstyle = _kind_cls(req, evs[0]["kind"]) if evs else ("", "")
            cls = "ym-d" + (" today" if iso == today else "") + (" has " + kcls if evs else "")
            tip = ' title="%s"' % esc(", ".join(e["title"] for e in evs)) if evs else ""
            cells.append(f'<a class="{cls}"{kstyle} href="{esc(link(req, "/calendar/day?" + qs(date=iso)))}"{tip}>{d.day}</a>')
        mhref = link(req, "/calendar?" + qs(m=f"{y:04d}-{mo:02d}", f=f))
        count = f"<small>{n}</small>" if n else ""
        months.append(f'<section class="ym"><a class="ym-h" href="{esc(mhref)}"><b>{esc(t(req, "cal.m%d" % mo))}</b>{count}</a>'
                      f'<div class="ym-w">{wd}</div><div class="ym-g">{"".join(cells)}</div></section>')
    grid = f'<div class="ygrid">{"".join(months)}</div>'
    lst = _list_card(req, t(req, "cal.this_year", y=y), _event_rows(req, events, names, today))

    def ylink(yy):
        return link(req, "/calendar?" + qs(view="year", y=yy, f=f, q=_q(req)))
    m = date.fromisoformat(today).month
    nav = ('<div class="cal-bar">' + _view_toggle(req, "year", flt, y, m) + '<div class="cal-bar-r">' +
           f'<div class="cal-nav"><a class="cal-arr" href="{esc(ylink(y - 1))}" aria-label="{esc(t(req, "cal.prev_year"))}">‹</a>'
           f'<b>{y}</b><a class="cal-arr" href="{esc(ylink(y + 1))}" aria-label="{esc(t(req, "cal.next_year"))}">›</a></div>'
           f'<a class="btn ghost sm" href="{esc(link(req, "/calendar?view=year"))}">{esc(t(req, "cal.today"))}</a>' + '</div></div>')
    add = f'<a class="btn" href="{esc(link(req, "/calendar/new"))}">+ {esc(t(req, "cal.new"))}</a>' if perms.can_manage_calendar(u) else ""
    keep = {"view": "year", "y": y, "q": _q(req)}
    top = f'<div class="cal-top">{_filter_html(req, flt, keep)}{_search_box(req, flt, keep)}{_legend(req, events)}</div>'
    return ui.layout(req, t(req, "nav.calendar"), nav + top + grid + lst, add)


# =====================================================================
#  BITTA KUN: shu kungi belgilar va kim ko'radi
# =====================================================================
@route("/calendar/day")
def calendar_day(req):
    u = req.user
    iso = req.query.get("date", "")
    if not valid_date(iso):
        raise HTTPError(404)
    today = db.today()
    names = _names()
    rows = [[f'<a href="{esc(ev_href(req, e))}">{esc(e["title"])}</a>'
             + (f' <small class="ev-time">{esc(ev_time(e))}</small>' if ev_time(e) else "")
             + (f'<br><small class="muted">↻ {esc(t(req, "cal.rec." + e["recurrence"]))}</small>' if e["recurrence"] != "none" else ""),
             _kind_badge(req, e["kind"]), _audience_html(req, e, tg, names), esc(e["cname"] or "—")]
            for _, e, tg in _events(u, iso, iso)]
    body = ui.card(t(req, "cal.day_events"), ui.table(
        [t(req, "cal.title"), t(req, "cal.kind"), t(req, "cal.seen_by"), t(req, "cal.creator")], rows) or ui.empty(req, "cal.day_empty"))
    if perms.can_manage_calendar(u) and not _can_add_on(u, iso, today):
        body += f'<p class="lead">{esc(t(req, "cal.err_past"))}</p>'
    act = f'<a class="btn ghost" href="{esc(link(req, "/calendar?" + qs(m=iso[:7])))}">← {esc(t(req, "nav.calendar"))}</a>'
    if _can_add_on(u, iso, today):
        act += f'<a class="btn" href="{esc(link(req, "/calendar/new?" + qs(date=iso)))}">+ {esc(t(req, "cal.new"))}</a>'
    return ui.layout(req, t(req, "cal.day_title", date=iso), body, act)


# =====================================================================
#  BELGI: ko'rish, yaratish, tahrirlash, o'chirish
# =====================================================================
# =====================================================================
#  TADBIR DAVOMATI: kim keldi / kelmadi (faqat rahbarlar va ruxsat berilganlar ko'radi)
# =====================================================================
EA_STATUSES = ("present", "late", "absent", "excused")


def _attendees(e, tg):
    """Tadbirga qaratilgan xodimlar."""
    if e["audience"] == "private":
        return db.q("SELECT * FROM users WHERE id=?", (e["creator_id"],))
    return [x for x in db.q("SELECT * FROM users WHERE is_active=1 ORDER BY full_name") if perms.event_reaches(x, e, tg)]


def _occ_list(e, today):
    """Davomat belgilanadigan sanalar: bugungacha bo'lgan oxirgi 24 ta (takrorlanmaydigan belgida - bitta)."""
    if e["event_date"] > today:
        return []
    return occurrences(e, e["event_date"], today)[-24:]


def _ea_badge(req, s):
    if not s:
        return f'<span class="badge soft">{esc(t(req, "ea.unmarked"))}</span>'
    return f'<span class="badge ea-{esc(s)}">{esc(t(req, "ea.s." + s))}</span>'


def _attendance_card(req, e, tg):
    u = req.user
    if not e["track_attendance"]:
        return ""
    occs = _occ_list(e, db.today())
    if not occs:
        return ui.card(t(req, "ea.title"), f'<p class="muted">{esc(t(req, "ea.future"))}</p>')
    occ = req.query.get("occ") if req.query.get("occ") in occs else occs[-1]
    marks = {r["user_id"]: r["status"] for r in db.q("SELECT user_id, status FROM event_attendance WHERE event_id=? AND occ_date=?",
                                                      (e["id"], occ))}
    if not perms.can_manage_event_attendance(u, e, tg):
        # Oddiy xodim faqat o'z holatini ko'radi
        if not perms.event_reaches(u, e, tg):
            return ""
        return ui.card(t(req, "ea.title"), f'<p>{esc(t(req, "ea.mine", date=occ))}: {_ea_badge(req, marks.get(u["id"]))}</p>')
    people = _attendees(e, tg)
    counts = {s: sum(1 for p in people if marks.get(p["id"]) == s) for s in EA_STATUSES}
    unmarked = sum(1 for p in people if p["id"] not in marks)
    stats = '<div class="stats">' + "".join(ui.stat(t(req, "ea.s." + s), counts[s]) for s in EA_STATUSES) + \
        ui.stat(t(req, "ea.unmarked"), unmarked) + "</div>"
    pick = ""
    if len(occs) > 1:
        opts = "".join(f'<option value="{o}"{" selected" if o == occ else ""}>{o}</option>' for o in reversed(occs))
        pick = (f'<form method="get" class="filters"><select name="occ" data-autosubmit aria-label="{esc(t(req, "cal.date"))}">'
                f'{opts}</select></form>')
    st_opts = [("", "—")] + [(s, t(req, "ea.s." + s)) for s in EA_STATUSES]
    rows = [[esc(p["full_name"]), ui.dept_chip(perms.primary_dept(p)),
             f'<select name="s_{p["id"]}" aria-label="{esc(p["full_name"])}">{ui.opt_list(st_opts, marks.get(p["id"], ""))}</select>']
            for p in people]
    quick = "".join(f'<button class="btn sm ghost" name="all" value="{s}">{esc(t(req, "ea.all_" + s))}</button>' for s in ("present", "absent"))
    form = (f'<form method="post" action="{esc(link(req, "/calendar/%d/attendance" % e["id"]))}">{ui.csrf_input(req)}'
            f'<input type="hidden" name="occ" value="{esc(occ)}">'
            f'{ui.table([t(req, "user.name"), t(req, "common.department"), t(req, "common.status")], rows) or ui.empty(req)}'
            f'<div class="evfoot">{quick}<button class="btn">{esc(t(req, "common.save"))}</button></div></form>')
    note = f'<p class="muted small">🔒 {esc(t(req, "ea.private_note"))}</p>'
    return ui.card(t(req, "ea.title_date", date=occ), pick + stats + form + note)


@route(r"/calendar/(?P<eid>\d+)/attendance", methods=("POST",))
def event_attendance(req, eid):
    u = req.user
    e = _get_event(int(eid))
    tg = perms.event_targets(e)
    require(perms.can_manage_event_attendance(u, e, tg))
    occ = req.f("occ")
    if occ not in _occ_list(e, db.today()):
        raise HTTPError(400)
    bulk = req.f("all") if req.f("all") in EA_STATUSES else None
    now, changed = db.now(), 0
    for p in _attendees(e, tg):
        s = bulk or req.f("s_%d" % p["id"])
        if s in EA_STATUSES:
            db.ex("""INSERT INTO event_attendance(event_id, occ_date, user_id, status, marked_by, marked_at) VALUES (?,?,?,?,?,?)
                     ON CONFLICT(event_id, occ_date, user_id) DO UPDATE SET status=excluded.status, marked_by=excluded.marked_by,
                     marked_at=excluded.marked_at""", (e["id"], occ, p["id"], s, u["id"], now))
            changed += 1
        elif s == "":
            db.ex("DELETE FROM event_attendance WHERE event_id=? AND occ_date=? AND user_id=?", (e["id"], occ, p["id"]))
    db.audit(u["id"], "EventAttendance", e["id"], None, {"date": occ, "marked": changed, "bulk": bulk})
    raise Redirect(link(req, f"/calendar/{e['id']}?" + qs(occ=occ, ok="common.saved")))


@route(r"/calendar/(?P<eid>\d+)")
def event_detail(req, eid):
    u = req.user
    e = db.q1("""SELECT e.*, c.full_name cname FROM calendar_events e LEFT JOIN users c ON c.id=e.creator_id
                 WHERE e.id=?""", (int(eid),))
    if not e:
        raise HTTPError(404)
    tg = perms.event_targets(e)
    require(perms.can_view_event(u, e, tg))
    names = _names()
    when = ui.due(req, e["event_date"]) if e["event_date"] >= db.today() else esc(e["event_date"])
    hidden = {"company": "cal.all_see", "chosen": "cal.hidden_others", "private": "cal.hidden_all"}[e["audience"]]
    info = [[esc(t(req, "cal.date")), when + (f' · <b>{esc(ev_time(e))}</b>' if ev_time(e) else "")],
            [esc(t(req, "cal.recurrence")), esc(t(req, "cal.rec." + e["recurrence"]))],
            [esc(t(req, "cal.kind")), _kind_badge(req, e["kind"])],
            [esc(t(req, "cal.seen_by")), _audience_html(req, e, tg, names) + f'<br><small class="muted">{esc(t(req, hidden))}</small>'],
            [esc(t(req, "cal.creator")), esc(e["cname"] or "—")]]
    if e["link"]:
        info.append([esc(t(req, "cal.link")),
                     f'<a href="{esc(e["link"])}" target="_blank" rel="noopener noreferrer nofollow">{esc(e["link"][:80])}</a>'])
    if e["notify"] != "off":
        info.append([esc(t(req, "cal.notify")), f'🔔 {esc(t(req, "cal.notify." + e["notify"]))}, {esc(e["notify_time"])}'])
    att = attachments_html(req, "event", e["id"], perms.can_edit_event(u, e, tg))
    files_card = ui.card(t(req, "file.files"), att) if att else ""
    if e["track_attendance"]:
        info.append([esc(t(req, "ea.track")), "✓ " + esc(t(req, "ea.track_yes"))])
    body = (f'<div class="cols"><div>{ui.card(t(req, "cal.note"), "<div class=desc>" + (esc(e["description"]) or "—") + "</div>")}{files_card}</div>'
            f'<div>{ui.card(t(req, "req.details"), ui.table(["", ""], info, "kv"))}</div></div>' + _attendance_card(req, e, tg))
    act = f'<a class="btn ghost" href="{esc(link(req, "/calendar?" + qs(m=e["event_date"][:7])))}">← {esc(t(req, "nav.calendar"))}</a>'
    if perms.can_edit_event(u, e, tg):
        act += (f'<a class="btn ghost" href="{esc(link(req, "/calendar/%d/edit" % e["id"]))}">{esc(t(req, "common.edit"))}</a>'
                f'<form method="post" action="{esc(link(req, "/calendar/%d/delete" % e["id"]))}" '
                f'data-confirm="{esc(t(req, "common.confirm_delete"))}">{ui.csrf_input(req)}'
                f'<button class="btn ghost danger">{esc(t(req, "common.delete"))}</button></form>')
    elif perms.can_manage_calendar(u) and perms.event_in_past(e) and not perms.can_mark_past(u):
        body = f'<div class="flash">🔒 {esc(t(req, "cal.past_locked"))}</div>' + body
    return ui.layout(req, e["title"], body, act)


def _clean_link(v):
    """Bo'sh yoki xavfsiz http(s) havola; aks holda None."""
    v = (v or "").strip()
    if not v:
        return ""
    if len(v) > 500 or any(ch.isspace() or ch in "<>\"'`" for ch in v):
        return None
    p = urlsplit(v)
    if p.scheme.lower() not in ("http", "https") or not p.netloc:
        return None
    return v


def _pick(req, field, rows, chosen, color=True):
    """Bo'lim / startap tanlash: logotipli dumaloq belgilar."""
    return ui.pick_grid(field, rows, chosen, color)


@route("/calendar/new", methods=("GET", "POST"))
@route(r"/calendar/(?P<eid>\d+)/edit", methods=("GET", "POST"))
def event_edit(req, eid=None):
    u = req.user
    ev = db.row_dict(_get_event(int(eid))) if eid else None
    old_tg = perms.event_targets(ev) if ev else (set(), set())
    if ev:
        require(perms.can_edit_event(u, ev, old_tg))
    else:
        require(perms.can_manage_calendar(u))
    depts = perms.calendar_dept_choices(u)
    vens = perms.calendar_venture_choices(u)
    dept_ids, ven_ids = {d["id"] for d in depts}, {v["id"] for v in vens}
    company_ok, past_ok = perms.can_post_company_wide(u), perms.can_mark_past(u)
    today = db.today()
    if ev:
        vals = {**ev, "depts": set(old_tg[0]), "vens": set(old_tg[1]),
                "viewers": {r["user_id"] for r in db.q("SELECT user_id FROM event_viewers WHERE event_id=?", (ev["id"],))}}
    else:
        qd = req.query.get("date", "")
        start_d = {req.dept_ctx["id"]} if req.dept_ctx and req.dept_ctx["id"] in dept_ids else set()
        if not company_ok and not start_d and len(depts) == 1:
            start_d = {depts[0]["id"]}
        vals = {"title": "", "description": "", "kind": "important", "recurrence": "none", "link": "", "notify": "off", "notify_time": "09:00",
                "start_time": "", "end_time": "",
                "event_date": qd if valid_date(qd) and (qd >= today or past_ok) else today,
                "audience": "chosen" if start_d or not company_ok else "company", "depts": start_d, "vens": set(),
                "track_attendance": 0, "viewers": set()}
    active_users = db.q("SELECT id, full_name, avatar, profession FROM users WHERE is_active=1 ORDER BY full_name")
    err = ""
    if req.method == "POST":
        # Tur: ro'yxatdan tanlanadi yoki yangisi yoziladi ("kind" - eski forma / standart kalit)
        kind_text = " ".join((req.f("kind_text") or req.f("kind")).split())
        nv = {"title": req.f("title"), "description": req.f("description"), "event_date": req.f("date"), "kind": kind_text,
              "audience": req.f("audience"), "recurrence": req.f("recurrence") or "none", "link": req.f("link"),
              "start_time": req.f("start_time"), "end_time": req.f("end_time")}
        if req.f("time_mode") and req.f("has_time") != "1":      # "Aniq vaqti bor" belgilanmagan - butun kun
            nv["start_time"] = nv["end_time"] = ""
        sel_d = {safe_int(x) for x in req.form_multi.get("dept", [])} - {None}
        sel_v = {safe_int(x) for x in req.form_multi.get("ven", [])} - {None}
        if "audience" not in req.form and "department" in req.form:  # eski forma: bitta bo'lim, bo'sh = butun kompaniya
            d0 = req.fi("department")
            nv["audience"] = "chosen" if d0 else "company"
            sel_d = {d0} if d0 else set()
        if nv["audience"] != "chosen":
            sel_d, sel_v = set(), set()
        clean = _clean_link(nv["link"])
        notify = req.f("notify") if req.f("notify") in EVENT_NOTIFY else "off"
        ntime = req.f("notify_time") or "09:00"
        track = 1 if req.f("track_attendance") == "1" else 0
        viewers = ({safe_int(x) for x in req.form_multi.get("viewer", [])} & {x["id"] for x in active_users}) if track else set()
        plan, ferr = files.validate_form(req)
        date_changed = not ev or nv["event_date"] != ev["event_date"]
        if (not nv["title"] or len(nv["title"]) > 200 or not (1 <= len(kind_text) <= 40) or len(nv["description"]) > 5000
                or nv["audience"] not in AUDIENCES or nv["recurrence"] not in RECURRENCES):
            err = t(req, "err.invalid")
        elif not valid_date(nv["event_date"]):
            err = t(req, "err.date")
        elif clean is None:
            err = t(req, "cal.err_link")
        elif not _TIME_RX.match(ntime):
            err = t(req, "err.invalid")
        elif (nv["start_time"] and not _TIME_RX.match(nv["start_time"])) or (nv["end_time"] and not _TIME_RX.match(nv["end_time"])):
            err = t(req, "err.invalid")
        elif nv["end_time"] and not nv["start_time"]:
            err = t(req, "cal.err_end_without_start")
        elif nv["start_time"] and nv["end_time"] and nv["end_time"] <= nv["start_time"]:
            err = t(req, "cal.err_time_order")
        elif ferr:
            err = t(req, ferr)
        elif not past_ok and date_changed and nv["event_date"] < today:
            err = t(req, "cal.err_past")
        elif nv["audience"] == "company" and not company_ok:
            err = t(req, "cal.err_scope")
        elif nv["audience"] == "chosen" and not (sel_d or sel_v):
            err = t(req, "cal.err_pick")
        elif not sel_d <= dept_ids or not sel_v <= ven_ids:
            err = t(req, "err.403")
        else:
            nv["link"] = clean
            nv["kind"] = resolve_kind(req, kind_text, req.f("kind_color"))
            first = min(sel_d) if sel_d else None
            now = db.now()
            cols = (nv["title"], nv["description"], nv["event_date"], nv["kind"], first, nv["audience"], nv["recurrence"], nv["link"])
            after = {**nv, "departments": sorted(sel_d), "ventures": sorted(sel_v)}
            if ev:
                db.ex("""UPDATE calendar_events SET title=?, description=?, event_date=?, kind=?, department_id=?, audience=?,
                         recurrence=?, link=?, updated_at=? WHERE id=?""", (*cols, now, ev["id"]))
                db.audit(u["id"], "CalendarEvent", ev["id"], {**ev, "departments": sorted(old_tg[0]), "ventures": sorted(old_tg[1])}, after)
                new_id = ev["id"]
            else:
                new_id = db.ex("""INSERT INTO calendar_events(title, description, event_date, kind, department_id, audience, recurrence,
                                  link, creator_id, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)""", (*cols, u["id"], now, now))
                db.audit(u["id"], "CalendarEvent", new_id, None, after)
            db.ex("UPDATE calendar_events SET notify=?, notify_time=?, track_attendance=?, start_time=?, end_time=? WHERE id=?",
                  (notify, ntime, track, nv["start_time"], nv["end_time"], new_id))
            if ledger.is_founder(u) and "ledger_bucket" in req.form:
                ledger.set_label(new_id, req.f("ledger_bucket"))
            db.ex("DELETE FROM event_viewers WHERE event_id=?", (new_id,))
            for x in sorted(viewers):
                db.ex("INSERT INTO event_viewers(event_id, user_id) VALUES (?,?)", (new_id, x))
            if req.form.get("remove_image") == "1":
                for a in files.listing("event", new_id, "image"):
                    files.delete(a["token"])
            files.apply(plan, "event", new_id, u["id"])
            db.ex("DELETE FROM calendar_targets WHERE event_id=?", (new_id,))
            for d in sorted(sel_d):
                db.ex("INSERT INTO calendar_targets(event_id, department_id) VALUES (?,?)", (new_id, d))
            for v in sorted(sel_v):
                db.ex("INSERT INTO calendar_targets(event_id, venture_id) VALUES (?,?)", (new_id, v))
            if not ev:
                e = db.q1("SELECT * FROM calendar_events WHERE id=?", (new_id,))
                for x in db.q("SELECT * FROM users WHERE is_active=1 AND id!=?", (u["id"],)):
                    if perms.event_reaches(x, e, (sel_d, sel_v)):
                        db.notify(x["id"], t(_lang(x["id"]), "notif.cal_new", date=nv["event_date"], title=nv["title"],
                                             name=u["full_name"]), f"/calendar/{new_id}")
            raise Redirect(link(req, f"/calendar/{new_id}?ok=common.saved"))
        vals = {**vals, **nv, "depts": sel_d, "vens": sel_v, "notify": notify, "notify_time": ntime,
                "track_attendance": track, "viewers": viewers}

    aud_opts = ui.opt_list([(a, AUD_ICON[a] + " " + t(req, "cal.aud." + a)) for a in AUDIENCES if a != "company" or company_ok],
                           vals["audience"])
    rec_opts = ui.opt_list([(r, t(req, "cal.rec." + r)) for r in RECURRENCES], vals["recurrence"])
    # Tur: qidiriladigan ro'yxat (datalist) + o'zingiz yozib yangi tur qo'shasiz
    kind_value = vals["kind"] if vals["kind"] not in KINDS and not str(vals["kind"]).startswith("c:") else _kind_label(req, vals["kind"])
    kind_list = "".join(f'<option value="{esc(_kind_label(req, k))}"></option>' for k in list(KINDS) + list(_kinds(req)))
    cur_kind = _kinds(req).get(vals["kind"]) if str(vals["kind"]).startswith("c:") else None
    kind_color = req.f("kind_color") if req.method == "POST" and _HEX_RX.match(req.f("kind_color") or "") else (
        cur_kind["color"] if cur_kind else KIND_COLORS[len(_kinds(req)) % len(KIND_COLORS)])
    # Tur nomi -> rangi (JS: mavjud turni tanlaganda rang ham o'zgaradi)
    builtin = {"important": "#d92d20", "task": "#0061fe", "meeting": "#c88a04", "holiday": "#1f8a4c"}
    kind_colors = json.dumps({**{r["name"].casefold(): r["color"] for r in _kinds(req).values()},
                              **{"!" + t(lg, "cal.kind." + k).casefold(): c for k, c in builtin.items() for lg in ("uz", "ru", "en")}},
                             ensure_ascii=False)
    swatches = "".join(f'<button type="button" class="swatch" data-color="{c}" style="--sw:{c}" aria-label="{c}" title="{c}"></button>'
                       for c in SWATCHES)
    # O'tgan sanadagi eski belgini tahrirlashda (sana o'zgarmasa) brauzer cheklovi xalaqit bermasin
    min_attr = "" if past_ok or (ev and ev["event_date"] < today) else f' min="{today}"'
    date_hint = t(req, "cal.past_ok") if past_ok else t(req, "cal.past_hint")
    picks = ""
    if depts:
        picks += f'<span class="pick-lbl">{esc(t(req, "cal.f_depts"))}</span>' + _pick(req, "dept", depts, vals["depts"])
    if vens:
        picks += f'<span class="pick-lbl">{esc(t(req, "cal.f_ventures"))}</span>' + _pick(req, "ven", vens, vals["vens"], color=False)
    back = link(req, f"/calendar/{ev['id']}" if ev else "/calendar?" + qs(m=(vals["event_date"] or today)[:7]))
    notify_opts = ui.opt_list([(k, t(req, "cal.notify." + k)) for k in EVENT_NOTIFY], vals.get("notify") or "off")
    track_opts = ui.opt_list([("0", t(req, "ea.track_no")), ("1", t(req, "ea.track_yes"))], str(vals.get("track_attendance") or 0))
    # Bosib tanlanadigan ro'yxat (Ctrl kerak emas) + qidiruv
    chips = []
    for x in active_users:
        ini = "".join(p[:1] for p in x["full_name"].split()[:2]).upper()
        av = (f'<img src="/users/{x["id"]}/avatar?v={esc(x["avatar"][:8])}" alt="">' if x["avatar"] else esc(ini))
        chips.append(f'<label class="vpick" data-name="{esc(x["full_name"].casefold())}"><input type="checkbox" name="viewer" value="{x["id"]}"'
                     f'{" checked" if x["id"] in vals["viewers"] else ""}><span class="vp-av">{av}</span>'
                     f'<span class="vp-n">{esc(x["full_name"])}<small>{esc(x["profession"] or "")}</small></span></label>')
    viewer_html = (f'<input type="search" class="vp-search" placeholder="{esc(t(req, "ppl.search"))}" aria-label="{esc(t(req, "ea.viewers"))}" data-filter-list="vp-list">'
                   f'<div class="vp-list" id="vp-list">{"".join(chips)}</div>')
    ledger_field = ""
    if ledger.is_founder(u):
        cur_lab = req.f("ledger_bucket") if req.method == "POST" else (ledger.label_of(ev["id"]) if ev else "")
        lopts = ui.opt_list([("auto", t(req, "led.auto"))] + [(k, t(req, "led.b." + k)) for k in ledger.LABELS], cur_lab or "auto")
        ledger_field = ui.field(t(req, "led.form_label"), f'<select name="ledger_bucket">{lopts}</select>')
    form = f"""<form method="post" class="card form evform" enctype="multipart/form-data">{ui.csrf_input(req)}
{f'<div class="flash err" role="alert">{esc(err)}</div>' if err else ''}
<div class="evgrid">
<div>
{ui.field(t(req, "cal.title"), f'<input name="title" required maxlength="200" placeholder="{esc(t(req, "cal.title_ph"))}" value="{esc(vals["title"])}">')}
<div class="g2">
{ui.field(t(req, "cal.audience"), f'<select name="audience">{aud_opts}</select>')}
{ui.field(t(req, "cal.kind"), f'<div class="kindrow"><input name="kind_text" list="kind-list" required maxlength="40" autocomplete="off" value="{esc(kind_value)}" placeholder="{esc(t(req, "cal.kind_ph"))}" data-kind-colors="{esc(kind_colors)}"><input type="color" name="kind_color" value="{esc(kind_color)}" aria-label="{esc(t(req, "cal.kind_color"))}" title="{esc(t(req, "cal.kind_color"))}"></div><div class="swatches" role="group" aria-label="{esc(t(req, "cal.kind_color"))}">{swatches}</div><datalist id="kind-list">{kind_list}</datalist>', t(req, "cal.kind_hint"))}
</div>
<div class="g2">
{ui.field(t(req, "cal.date"), f'<input type="date" name="date" required{min_attr} value="{esc(vals["event_date"] or "")}">', date_hint)}
{ui.field(t(req, "cal.recurrence"), f'<select name="recurrence">{rec_opts}</select>', t(req, "cal.rec_hint"))}
</div>
<input type="hidden" name="time_mode" value="1">
<label class="chk"><input type="checkbox" name="has_time" value="1"{" checked" if vals.get("start_time") else ""}> 🕒 {esc(t(req, "cal.has_time"))}</label>
<div class="g2" data-showif="has_time=1">
{ui.field(t(req, "cal.start_time"), f'<input type="time" name="start_time" value="{esc(vals.get("start_time") or "")}">', t(req, "cal.time_hint"))}
{ui.field(t(req, "cal.end_time"), f'<input type="time" name="end_time" value="{esc(vals.get("end_time") or "")}">')}
</div>
{ledger_field}
{ui.field(t(req, "cal.note"), f'<textarea name="description" rows="7" maxlength="5000" placeholder="{esc(t(req, "cal.note_ph"))}">{esc(vals["description"])}</textarea>', t(req, "cal.note_hint"))}
</div>
<div>
{ui.field(t(req, "cal.link"), f'<input type="url" name="link" maxlength="500" placeholder="https://" value="{esc(vals["link"] or "")}">')}
<div class="g2">
{ui.field(t(req, "cal.notify"), f'<select name="notify">{notify_opts}</select>')}
{ui.field(t(req, "cal.notify_time"), f'<input type="time" name="notify_time" value="{esc(vals["notify_time"] or "09:00")}">')}
</div>
{upload_fields(req, "event", ev["id"] if ev else None)}
{ui.field(t(req, "ea.track"), f'<select name="track_attendance">{track_opts}</select>', t(req, "ea.track_hint"))}
<div class="aud-box" data-showif="track_attendance=1">
<span class="fld-t">{esc(t(req, "ea.viewers"))}</span>
{viewer_html}
<em class="muted small">{esc(t(req, "ea.viewers_hint2"))}</em>
</div>
<div class="aud-box" data-showif="audience=chosen">
<span class="fld-t">{esc(t(req, "cal.pick"))}</span>
{picks or ui.empty(req)}
<em class="muted small">{esc(t(req, "cal.pick_hint"))}</em>
</div>
<p class="aud-note" data-showif="audience=company">🌐 {esc(t(req, "cal.all_see"))}</p>
<p class="aud-note" data-showif="audience=private">🔒 {esc(t(req, "cal.hidden_all"))}</p>
</div>
</div>
<div class="evfoot"><a class="btn ghost" href="{esc(back)}">{esc(t(req, "common.cancel"))}</a><button class="btn">{esc(t(req, "common.save"))}</button></div>
</form>"""
    return ui.layout(req, t(req, "cal.edit") if ev else t(req, "cal.new"), form)


@route(r"/calendar/(?P<eid>\d+)/delete", methods=("POST",))
def event_delete(req, eid):
    e = _get_event(int(eid))
    tg = perms.event_targets(e)
    require(perms.can_edit_event(req.user, e, tg))
    files.delete_for("event", e["id"])
    db.ex("DELETE FROM calendar_events WHERE id=?", (e["id"],))
    db.audit(req.user["id"], "CalendarEvent", e["id"], {**dict(e), "departments": sorted(tg[0]), "ventures": sorted(tg[1])}, None)
    raise Redirect(link(req, "/calendar?" + qs(m=e["event_date"][:7], ok="common.deleted")))
