"""Tashkiliy tuzilma (v2): o'rinlar (seat), org chart, rol katalogi, KPI, maosh, qarorlar jurnali.

- O'rin = bitta egasi bor mas'uliyat. Org chart o'rinlardan avtomatik chiziladi.
- KPI ball = haqiqiy / maqsad. 70% dan past - bonus yo'q; savdo bo'lmagan o'rinlar uchun 120% chegarasi; savdo komissiyasi cheksiz.
- Maosh = oylik (rank bandi) + KPI bonusi + komissiya. Faqat tushgan pul hisobga olinadi.
- Tizimga yozilmagan qaror qabul qilinmagan hisoblanadi.
"""
from . import db, money as M, perms_v2 as P, ui
from .i18n import t
from .perms import require
from .web import HTTPError, Redirect, esc, finite_float, link, money, qs, route, valid_date

SEAT_ST = ("working", "partial", "covered", "vacant", "reserve")


def _tabs(req, active):
    u = req.user
    items = [("/org", "org.tab.chart"), ("/org/roles", "org.tab.roles"), ("/org/kpi", "org.tab.kpi"), ("/org/pay", "org.tab.pay"),
             ("/org/decisions", "org.tab.decisions")]
    if not (P.is_council(u) or P.is_admin(u)):
        items = [i for i in items if i[0] != "/org/decisions"]
    return '<div class="tabs">' + "".join(
        f'<a class="{"on" if h == active else ""}" href="{esc(link(req, h))}">{esc(t(req, k))}</a>' for h, k in items) + "</div>"


def _seats():
    return db.q("""SELECT s.*, o.full_name owner, b.full_name backup, d.name dname, d.color FROM seats s
                   LEFT JOIN users o ON o.id=s.owner_id LEFT JOIN users b ON b.id=s.backup_id
                   LEFT JOIN departments d ON d.id=s.unit_id ORDER BY s.position, s.id""")


def _roman(r):
    return {1: "I", 2: "II", 3: "III", 4: "IV", 5: "V"}.get(r, "—")


def kpi_score(k, is_sales):
    """KPI foizi va bonus koeffitsiyenti (0 .. 1.2, savdoda cheksiz)."""
    if not k or not k["target"]:
        return None, 0.0
    pct = k["actual"] / k["target"] * 100
    floor, cap = M.setting_f("kpi_floor_pct", 70), M.setting_f("kpi_cap_pct", 120)
    if pct < floor:
        return round(pct), 0.0
    return round(pct), (pct if is_sales else min(pct, cap)) / 100


# =====================================================================
#  ORG CHART
# =====================================================================
@route("/org")
def org_chart(req):
    u = req.user
    require(P.can_view_org(u))
    seats = _seats()
    kids = {}
    for s in seats:
        kids.setdefault(s["reports_to_id"], []).append(s)

    def node(s):
        ch = kids.get(s["id"], [])
        owner = esc(s["owner"]) if s["owner"] else f'<em>{esc(t(req, "seat.no_owner"))}</em>'
        card = (f'<a class="seat st-{esc(s["status"])}" href="{esc(link(req, "/org/seats/%d" % s["id"]))}" style="--c:{esc(s["color"] or "#888")}">'
                f'<span class="rk">{_roman(s["rank"])}</span><b>{esc(s["name"])}</b><small>{owner}</small>'
                f'<i class="sst">{esc(t(req, "seat.st." + s["status"]))}</i></a>')
        return f'<li>{card}' + (f'<ul>{"".join(node(c) for c in ch)}</ul>' if ch else "") + "</li>"
    roots = kids.get(None, [])
    legend = "".join(f'<span class="lg st-{s}"><i></i>{esc(t(req, "seat.st." + s))}</span>' for s in SEAT_ST)
    chart = f'<div class="orgwrap"><ul class="org">{"".join(node(r) for r in roots)}</ul></div><div class="legend">{legend}</div>'
    units = db.q("SELECT * FROM departments WHERE is_active=1 ORDER BY unit_type, name")
    if not P.is_admin(u):
        units = [d for d in units if not d["is_hidden"]]
    utbl = ui.table([t(req, "unit.name"), t(req, "unit.type"), t(req, "unit.legal"), t(req, "unit.pnl"), t(req, "unit.head_seat")],
                    [[ui.dept_chip(d), esc(t(req, "unit." + d["unit_type"])), esc(d["legal_entity"] or "—"), esc(t(req, "pnlk." + d["pnl_kind"])),
                      esc(next((s["name"] for s in seats if s["id"] == d["head_seat_id"]), "—"))] for d in units])
    act = f'<a class="btn" href="{esc(link(req, "/org/seats/new"))}">+ {esc(t(req, "seat.new"))}</a>' if P.can_edit_org(u) else ""
    return ui.layout(req, t(req, "nav.org"), _tabs(req, "/org") + ui.card(t(req, "org.chart"), chart) + ui.card(t(req, "org.units"), utbl), act)


@route("/org/seats/new", methods=("GET", "POST"))
@route(r"/org/seats/(?P<sid>\d+)", methods=("GET", "POST"))
def seat_edit(req, sid=None):
    u = req.user
    require(P.can_view_org(u))
    s = db.row_dict(db.q1("SELECT * FROM seats WHERE id=?", (int(sid),))) if sid else None
    if sid and not s:
        raise HTTPError(404)
    can_edit = P.can_edit_org(u)
    if not s:
        require(can_edit)
    err = ""
    if req.method == "POST":
        require(can_edit)
        data = {"name": req.f("name")[:120], "rank": req.fi("rank"), "unit_id": req.fi("unit"), "mission": req.f("mission")[:1000],
                "north_star": req.f("north_star")[:200], "target": req.f("target")[:200], "decision_rights": req.f("rights")[:1000],
                "approval_limit": max(0.0, req.ff("limit", 0)), "owner_id": req.fi("owner"), "backup_id": req.fi("backup"),
                "status": req.f("status"), "reports_to_id": req.fi("parent"), "is_sales": 1 if req.form.get("is_sales") else 0}
        code = (s["code"] if s else req.f("code").lower())[:40]
        if not data["name"] or data["status"] not in SEAT_ST or (data["rank"] and data["rank"] not in P.RANKS):
            err = t(req, "err.invalid")
        elif not s and (not code or not code.replace("_", "").isalnum() or db.q1("SELECT 1 FROM seats WHERE code=?", (code,))):
            err = t(req, "seat.err_code")
        elif s and data["reports_to_id"] and _is_descendant(data["reports_to_id"], s["id"]):
            err = t(req, "seat.err_loop")
        else:
            if s:
                db.ex("""UPDATE seats SET name=?, rank=?, unit_id=?, mission=?, north_star=?, target=?, decision_rights=?, approval_limit=?,
                         owner_id=?, backup_id=?, status=?, reports_to_id=?, is_sales=? WHERE id=?""", (*data.values(), s["id"]))
                db.audit(u["id"], "Seat", s["id"], s, data)
                sid = s["id"]
            else:
                sid = db.ex("""INSERT INTO seats(code, name, rank, unit_id, mission, north_star, target, decision_rights, approval_limit, owner_id,
                               backup_id, status, reports_to_id, is_sales, position, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                            (code, *data.values(), 99, db.now()))
                db.audit(u["id"], "Seat", sid, None, {**data, "code": code})
            roles = [r.strip()[:80] for r in req.f("roles").split("\n") if r.strip()][:30]
            db.ex("DELETE FROM seat_roles WHERE seat_id=?", (sid,))
            for r in roles:
                db.ex("INSERT INTO seat_roles(seat_id, role_name) VALUES (?,?)", (sid, r))
            if data["owner_id"] and data["rank"]:
                # O'rin egasi kamida o'rin rankiga ega bo'ladi
                db.ex("UPDATE users SET rank=? WHERE id=? AND role!='admin' AND (rank IS NULL OR rank > ?)",
                      (data["rank"], data["owner_id"], data["rank"]))
            raise Redirect(link(req, f"/org/seats/{sid}?ok=common.saved"))
        s = {**(s or {}), **data, "code": code}
    s = s or {"name": "", "code": "", "rank": 3, "unit_id": None, "mission": "", "north_star": "", "target": "", "decision_rights": "",
              "approval_limit": 0, "owner_id": None, "backup_id": None, "status": "vacant", "reports_to_id": None, "is_sales": 0, "id": None}
    users = db.q("SELECT id, full_name AS name FROM users WHERE is_active=1 AND role!='admin' ORDER BY full_name")
    units = db.q("SELECT id, name FROM departments WHERE is_active=1 ORDER BY name")
    parents = [x for x in db.q("SELECT id, name FROM seats ORDER BY position") if x["id"] != s.get("id")]
    roles = "\n".join(r["role_name"] for r in db.q("SELECT role_name FROM seat_roles WHERE seat_id=?", (s.get("id") or 0,)))
    dis = "" if can_edit else " disabled"
    ranks = ui.opt_list([("", "—")] + [(str(r), f"{_roman(r)} · {t(req, 'rank.' + str(r))}") for r in P.RANKS], str(s["rank"] or ""))
    code_f = "" if s.get("id") else ui.field(t(req, "seat.code") + " *", '<input name="code" required maxlength="40" pattern="[a-z0-9_]+">', t(req, "seat.code_hint"))
    form = f"""<form method="post" class="card form">{ui.csrf_input(req)}
{f'<div class="flash err">{esc(err)}</div>' if err else ''}
<div class="g2">
{ui.field(t(req, "seat.name") + " *", f'<input name="name" required maxlength="120" value="{esc(s["name"])}"{dis}>')}
{code_f}
{ui.field(t(req, "seat.rank"), f'<select name="rank"{dis}>{ranks}</select>')}
{ui.field(t(req, "common.department"), f'<select name="unit"{dis}>{ui.options(units, s["unit_id"], empty="—")}</select>')}
{ui.field(t(req, "seat.owner"), f'<select name="owner"{dis}>{ui.options(users, s["owner_id"], empty="—")}</select>')}
{ui.field(t(req, "seat.backup"), f'<select name="backup"{dis}>{ui.options(users, s["backup_id"], empty="—")}</select>')}
{ui.field(t(req, "common.status"), f'<select name="status"{dis}>{ui.opt_list([(x, t(req, "seat.st." + x)) for x in SEAT_ST], s["status"])}</select>')}
{ui.field(t(req, "seat.reports_to"), f'<select name="parent"{dis}>{ui.options(parents, s["reports_to_id"], empty="—")}</select>')}
{ui.field(t(req, "seat.north_star"), f'<input name="north_star" maxlength="200" value="{esc(s["north_star"])}"{dis}>')}
{ui.field(t(req, "seat.target"), f'<input name="target" maxlength="200" value="{esc(s["target"])}"{dis}>')}
{ui.field(t(req, "seat.limit"), f'<input name="limit" type="number" min="0" step="100000" value="{int(s["approval_limit"] or 0)}"{dis}>')}
<label class="chk"><input type="checkbox" name="is_sales" value="1" {"checked" if s["is_sales"] else ""}{dis}> {esc(t(req, "seat.is_sales"))}</label>
</div>
{ui.field(t(req, "seat.mission"), f'<textarea name="mission" rows="2"{dis}>{esc(s["mission"])}</textarea>')}
{ui.field(t(req, "seat.rights"), f'<textarea name="rights" rows="2"{dis}>{esc(s["decision_rights"])}</textarea>')}
{ui.field(t(req, "seat.roles"), f'<textarea name="roles" rows="3"{dis}>{esc(roles)}</textarea>', t(req, "seat.roles_hint"))}
{f'<div class="form-actions"><button class="btn">{esc(t(req, "common.save"))}</button></div>' if can_edit else ''}
</form>"""
    hist = ""
    if s.get("id") and P.can_view_kpi(u, s):
        ks = db.q("SELECT * FROM kpis WHERE seat_id=? ORDER BY period DESC LIMIT 12", (s["id"],))
        hist = ui.card(t(req, "kpi.history"), ui.table([t(req, "kpi.period"), t(req, "kpi.target"), t(req, "kpi.actual"), t(req, "kpi.score")],
                       [[esc(k["period"]), f'{k["target"]:g}', f'{k["actual"]:g}', f'{kpi_score(k, s["is_sales"])[0]}%'] for k in ks]) or ui.empty(req))
    return ui.layout(req, s["name"] or t(req, "seat.new"), _tabs(req, "/org") + form + hist)


def _is_descendant(candidate, seat_id):
    """candidate o'rni seat_id ning ostidami (aylana bog'lanishni oldini olish)."""
    seen = set()
    cur = candidate
    while cur and cur not in seen:
        if cur == seat_id:
            return True
        seen.add(cur)
        r = db.q1("SELECT reports_to_id FROM seats WHERE id=?", (cur,))
        cur = r["reports_to_id"] if r else None
    return False


@route("/org/roles")
def role_catalog(req):
    u = req.user
    require(P.can_view_org(u))
    rows = db.q("""SELECT r.role_name, s.id, s.name, s.status, o.full_name owner FROM seat_roles r JOIN seats s ON s.id=r.seat_id
                   LEFT JOIN users o ON o.id=s.owner_id ORDER BY r.role_name""")
    tbl = ui.table([t(req, "org.role"), t(req, "org.covered_by"), t(req, "seat.owner"), t(req, "common.status")],
                   [[esc(r["role_name"]), f'<a href="{esc(link(req, "/org/seats/%d" % r["id"]))}">{esc(r["name"])}</a>', esc(r["owner"] or "—"),
                     esc(t(req, "seat.st." + r["status"]))] for r in rows])
    return ui.layout(req, t(req, "org.tab.roles"), _tabs(req, "/org/roles") + f'<p class="muted">{esc(t(req, "org.roles_note"))}</p>'
                     + (tbl or ui.empty(req)))


# =====================================================================
#  KPI
# =====================================================================
@route("/org/kpi", methods=("GET", "POST"))
def kpi_page(req):
    u = req.user
    require(P.can_view_org(u))
    period = req.query.get("period") or req.f("period") or M.month_of()
    if len(period) != 7 or not valid_date(period + "-01"):
        period = M.month_of()
    seats = [s for s in _seats() if s["status"] != "reserve" and P.can_view_kpi(u, s)]
    if req.method == "POST":
        n = 0
        for s in seats:
            if not P.can_edit_kpi(u, s):
                continue
            tg, ac = req.f(f"t{s['id']}"), req.f(f"a{s['id']}")
            if tg == "" and ac == "":
                continue
            tgv, acv = finite_float(tg or 0, None), finite_float(ac or 0, None)
            if tgv is None or acv is None or tgv <= 0:
                continue
            db.ex("""INSERT INTO kpis(seat_id, period, target, actual, created_at) VALUES (?,?,?,?,?)
                     ON CONFLICT(seat_id, period) DO UPDATE SET target=excluded.target, actual=excluded.actual""",
                  (s["id"], period, tgv, acv, db.now()))
            n += 1
        db.audit(u["id"], "KPI", None, None, {"period": period, "rows": n})
        raise Redirect(link(req, "/org/kpi?" + qs(period=period, ok="common.saved")))
    ks = {k["seat_id"]: k for k in db.q("SELECT * FROM kpis WHERE period=?", (period,))}
    trs, editable = [], False
    for s in seats:
        k = ks.get(s["id"])
        pct, fac = kpi_score(k, s["is_sales"])
        ed = P.can_edit_kpi(u, s)
        editable = editable or ed
        tv = f'{k["target"]:g}' if k else ""
        av = f'{k["actual"]:g}' if k else ""
        if ed:
            tg = f'<input name="t{s["id"]}" type="number" step="any" min="0" value="{tv}">'
            ac = f'<input name="a{s["id"]}" type="number" step="any" min="0" value="{av}">'
        else:
            tg, ac = tv or "—", av or "—"
        score = "—" if pct is None else f'<b class="{"pos" if fac else "neg"}">{pct}%</b>'
        trs.append([f'<a href="{esc(link(req, "/org/seats/%d" % s["id"]))}">{esc(s["name"])}</a>', esc(s["owner"] or "—"),
                    esc(s["north_star"] or "—"), tg, ac, score])
    tbl = ui.table([t(req, "seat.name"), t(req, "seat.owner"), t(req, "seat.north_star"), t(req, "kpi.target"), t(req, "kpi.actual"),
                    t(req, "kpi.score")], trs)
    floor, cap = M.setting_f("kpi_floor_pct", 70), M.setting_f("kpi_cap_pct", 120)
    note = f'<p class="muted">{esc(t(req, "kpi.rules", f=f"{floor:g}", c=f"{cap:g}"))}</p>'
    filt = f'<input type="month" name="period" value="{esc(period)}" form="kpif" data-autosubmit>'
    body = (f'<form id="kpif" class="filters" method="get">{filt}</form>' + note
            + (f'<form method="post">{ui.csrf_input(req)}<input type="hidden" name="period" value="{esc(period)}">{tbl}'
               f'<div class="form-actions"><button class="btn">{esc(t(req, "common.save"))}</button></div></form>' if editable and tbl else (tbl or ui.empty(req))))
    return ui.layout(req, t(req, "org.tab.kpi"), _tabs(req, "/org/kpi") + body)


# =====================================================================
#  MAOSH: oylik + KPI bonusi + komissiya (faqat tushgan pul)
# =====================================================================
def payroll_row(user, month):
    base = user["monthly_salary"] if user["salary_paid"] and (not user["salary_start"] or user["salary_start"] <= month + "-31") else 0
    seat = db.q1("SELECT * FROM seats WHERE owner_id=? ORDER BY rank LIMIT 1", (user["id"],))
    k = db.q1("SELECT * FROM kpis WHERE seat_id=? AND period=?", (seat["id"], month)) if seat else None
    pct, fac = kpi_score(k, seat["is_sales"] if seat else 0)
    bonus = (user["bonus_target"] or 0) * fac if user["salary_paid"] else 0
    received = db.q1("""SELECT COALESCE(SUM(x.amount),0) s FROM transactions x
                        LEFT JOIN deals d ON d.id=x.deal_id LEFT JOIN retainers r ON r.id=x.retainer_id
                        WHERE x.direction='in' AND x.status='posted' AND substr(x.tx_date,1,7)=?
                        AND (d.owner_id=? OR r.owner_id=?)""", (month, user["id"], user["id"]))["s"]
    commission = received * (user["commission_pct"] or 0) / 100 if user["salary_paid"] else 0
    return {"base": base, "kpi": pct, "bonus": bonus, "received": received, "commission": commission, "total": base + bonus + commission,
            "seat": seat["name"] if seat else ""}


@route("/org/pay")
def payroll(req):
    u = req.user
    require(P.can_view_org(u) or P.rank(u) == 5)
    month = req.query.get("month") or M.month_of()
    if len(month) != 7 or not valid_date(month + "-01"):
        month = M.month_of()
    users = [x for x in db.q("SELECT * FROM users WHERE is_active=1 AND role!='admin' ORDER BY full_name") if P.can_view_pay(u, x["id"])]
    trs, total = [], 0
    for x in users:
        p = payroll_row(x, month)
        total += p["total"]
        trs.append([f'<a href="{esc(link(req, "/users/%d" % x["id"]))}">{esc(x["full_name"])}</a>',
                    f'{_roman(P.rank(x))} · {esc(p["seat"] or "—")}', money(p["base"]), "—" if p["kpi"] is None else f'{p["kpi"]}%',
                    money(p["bonus"]), money(p["commission"]), f'<b>{money(p["total"])}</b>'])
    tbl = ui.table([t(req, "user.name"), t(req, "pay.rank_seat"), t(req, "pay.base"), t(req, "kpi.score"), t(req, "pay.bonus"),
                    t(req, "pay.commission"), t(req, "pay.total")], trs)
    stats = ""
    if P.rank(u) == 1 or P.is_admin(u):
        rev = M.revenue(month)
        share = round(total / rev * 100) if rev else 0
        lim = M.setting_f("payroll_max_pct", 50)
        stats = (f'<div class="stats">{ui.stat(t(req, "pay.total_all"), money(total))}'
                 f'<div class="stat {"good" if rev and share <= lim else "bad"}"><small>{esc(t(req, "rule.payroll"))}</small><b>{share}%</b>'
                 f'<span>≤ {lim:g}%</span></div></div>')
    filt = f'<form class="filters" method="get"><input type="month" name="month" value="{esc(month)}" data-autosubmit></form>'
    note = f'<p class="muted">{esc(t(req, "pay.note"))}</p>'
    return ui.layout(req, t(req, "org.tab.pay"), _tabs(req, "/org/pay") + filt + stats + note + (tbl or ui.empty(req)))


# =====================================================================
#  QARORLAR JURNALI
# =====================================================================
@route("/org/decisions", methods=("GET", "POST"))
def decisions(req):
    u = req.user
    require(P.is_council(u) or P.is_admin(u))
    err = ""
    if req.method == "POST":
        require(P.can_log_decision(u))
        text, day = req.f("text")[:1000], req.f("date") or db.today()
        by = req.fi("by") or u["id"]
        if not text:
            err = t(req, "err.invalid")
        elif not valid_date(day) or day > db.today():
            err = t(req, "err.date")
        else:
            did = db.ex("INSERT INTO decisions(text, decided_by, decided_on, approval_id, created_by, created_at) VALUES (?,?,?,?,?,?)",
                        (text, by, day, req.fi("approval"), u["id"], db.now()))
            db.audit(u["id"], "Decision", did, None, {"text": text, "decided_by": by, "date": day})
            raise Redirect(link(req, "/org/decisions?ok=common.saved"))
    rows = db.q("""SELECT d.*, x.full_name who FROM decisions d LEFT JOIN users x ON x.id=d.decided_by ORDER BY d.decided_on DESC, d.id DESC LIMIT 200""")
    tbl = ui.table([t(req, "dec.date"), t(req, "dec.text"), t(req, "dec.by"), t(req, "dec.approval")],
                   [[esc(r["decided_on"]), esc(r["text"]), esc(r["who"] or "—"),
                     f'<a href="{esc(link(req, "/money/approvals/%d" % r["approval_id"]))}">#{r["approval_id"]}</a>' if r["approval_id"] else "—"] for r in rows])
    form = ""
    if P.can_log_decision(u):
        council = db.q("SELECT id, full_name AS name FROM users WHERE is_active=1 AND rank IN (1,2) ORDER BY rank, full_name")
        appr = db.q("SELECT id, '#' || id || ' ' || title AS name FROM approvals ORDER BY id DESC LIMIT 50")
        err_html = f'<div class="flash err">{esc(err)}</div>' if err else ""
        by_sel = f'<select name="by">{ui.options(council, u["id"])}</select>'
        date_in = f'<input type="date" name="date" max="{db.today()}" value="{db.today()}">'
        appr_sel = f'<select name="approval">{ui.options(appr, None, empty="—")}</select>'
        form = (f'<form method="post" class="card form">{ui.csrf_input(req)}{err_html}'
                f'{ui.field(t(req, "dec.text") + " *", "<textarea name=text rows=2 required maxlength=1000></textarea>")}'
                f'<div class="g2">{ui.field(t(req, "dec.by"), by_sel)}{ui.field(t(req, "dec.date"), date_in)}'
                f'{ui.field(t(req, "dec.approval"), appr_sel)}</div>'
                f'<div class="form-actions"><button class="btn">+ {esc(t(req, "dec.add"))}</button></div></form>')
    note = f'<p class="lead">{esc(t(req, "dec.rule"))}</p>'
    return ui.layout(req, t(req, "org.tab.decisions"), _tabs(req, "/org/decisions") + note + form + (tbl or ui.empty(req)))
