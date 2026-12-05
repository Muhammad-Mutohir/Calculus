"""Pul va tasdiqlar (v2), Kengash paneli, kunlik/haftalik hisobot shakllari.

- Har bir tushum va to'lov 24 soat ichida kiritiladi: summa, birlik yoki venture, toifa, usul (bank, karta, naqd).
- Chiqim tasdiqdan o'tadi: chegaradan past -> COO; chegara va undan yuqori -> Asoschi; venture/grant puli -> doim Asoschi.
  Qaror qila oladigan odam (asoschi) kiritsa - darhol tasdiqlangan hisoblanadi.
- Grant va investitsiya venture hisobiga yoziladi, daromadga qo'shilmaydi.
"""
import json
from datetime import date, timedelta

from . import approvals, db, money as M, perms_v2 as P, ui
from .i18n import t
from .perms import require
from .web import HTTPError, Redirect, esc, link, money, qs, route, valid_date


def _tabs(req, active):
    u = req.user
    items = []
    if P.can_view_money(u):
        items.append(("/money", "money.tab.ledger"))
    items.append(("/money/approvals", "money.tab.approvals"))
    if P.can_view_money(u):
        items.append(("/money/rules", "money.tab.rules"))
    n = len(approvals.pending_for(u))
    out = []
    for h, k in items:
        b = f' <b class="nb">{n}</b>' if h == "/money/approvals" and n else ""
        out.append(f'<a class="{"on" if h == active else ""}" href="{esc(link(req, h))}">{esc(t(req, k))}{b}</a>')
    return '<div class="tabs">' + "".join(out) + "</div>"


def _scope_ok(u, row):
    scope = P.money_scope(u)
    return scope is None or row["unit_id"] in scope or row["created_by"] == u["id"]


# =====================================================================
#  TUSHUM VA TO'LOVLAR
# =====================================================================
@route("/money")
def ledger(req):
    u = req.user
    if not P.can_view_money(u):
        raise Redirect(link(req, "/money/approvals"))
    month = req.query.get("month") or M.month_of()
    if len(month) != 7 or not valid_date(month + "-01"):
        month = M.month_of()
    scope = P.money_scope(u)
    rows = [x for x in db.q("""SELECT x.*, d.name dname, d.color, v.name vname FROM transactions x
                               LEFT JOIN departments d ON d.id=x.unit_id LEFT JOIN ventures v ON v.id=x.venture_id
                               WHERE substr(x.tx_date,1,7)=? ORDER BY x.tx_date DESC, x.id DESC""", (month,)) if _scope_ok(u, x)]
    units = None if scope is None else scope
    rev, out = M.revenue(month, units), M.spend(month, units)
    stats = ui.stat(t(req, "money.revenue"), money(rev)) + ui.stat(t(req, "money.spend"), money(out)) + ui.stat(t(req, "money.net"), money(rev - out))
    if scope is None:
        rw = M.runway_months()
        stats += ui.stat(t(req, "money.balance"), money(M.balance()), t(req, "money.runway", n="—" if rw is None else f"{rw:g}"))
    trs = []
    for x in rows:
        sign = "+" if x["direction"] == "in" else "−"
        where = (ui.dept_chip({"name": x["dname"], "color": x["color"]}) if x["dname"] else "") + (f' <span class="badge">{esc(x["vname"])}</span>' if x["vname"] else "")
        st = "" if x["status"] == "posted" else _st(req, x["status"], x["approval_id"])
        trs.append([esc(x["tx_date"]), f'<b class="{"pos" if x["direction"] == "in" else "neg"}">{sign}{money(x["amount"])}</b>', where or "—",
                    esc(t(req, "cat." + x["category"])), esc(t(req, "paym." + x["method"])),
                    esc(x["note"][:80]), st])
    tbl = ui.table([t(req, "tx.date"), t(req, "tx.amount"), t(req, "tx.where"), t(req, "tx.category"), t(req, "tx.method"), t(req, "tx.note"), ""], trs)
    filt = f'<form class="filters" method="get"><input type="month" name="month" value="{esc(month)}" data-autosubmit></form>'
    act = ""
    if P.can_add_transaction(u):
        act = f'<a class="btn" href="{esc(link(req, "/money/new"))}">+ {esc(t(req, "tx.new"))}</a>'
    if P.rank(u) == 1 or P.is_coo(u):
        closed = db.q1("SELECT * FROM month_closes WHERE month=?", (M.prev_month(M.month_of()),))
        if not closed:
            act = (f'<form method="post" action="{esc(link(req, "/money/close"))}" class="inl">{ui.csrf_input(req)}'
                   f'<button class="btn ghost">{esc(t(req, "money.close", m=M.prev_month(M.month_of())))}</button></form> ') + act
    note = f'<p class="muted">{esc(t(req, "money.rule_24h"))}</p>'
    return ui.layout(req, t(req, "nav.money"), _tabs(req, "/money") + filt + f'<div class="stats">{stats}</div>' + note + (tbl or ui.empty(req)), act)


def _st(req, status, aid):
    b = f'<span class="badge st-{esc(status)}">{esc(t(req, "tx.st." + status))}</span>'
    return f'<a href="{esc(link(req, "/money/approvals/%d" % aid))}">{b}</a>' if aid else b


@route("/money/new", methods=("GET", "POST"))
def tx_new(req):
    u = req.user
    require(P.can_add_transaction(u))
    err = ""
    scope = P.money_scope(u)
    vals = {"direction": "in", "amount": "", "unit_id": None, "venture_id": None, "category": "project", "method": "bank",
            "tx_date": db.today(), "note": "", "client_id": None}
    if req.method == "POST":
        vals = {"direction": req.f("direction"), "amount": req.ff("amount", 0), "unit_id": req.fi("unit"), "venture_id": req.fi("venture"),
                "category": req.f("category"), "method": req.f("method"), "tx_date": req.f("date"), "note": req.f("note")[:300],
                "client_id": req.fi("client")}
        cats = M.IN_CATS if vals["direction"] == "in" else M.OUT_CATS
        if vals["direction"] not in ("in", "out") or vals["category"] not in cats or vals["method"] not in M.METHODS or vals["amount"] <= 0:
            err = t(req, "err.invalid")
        elif not valid_date(vals["tx_date"]) or vals["tx_date"] > db.today():
            err = t(req, "err.date")
        elif vals["category"] in M.NON_REVENUE and not vals["venture_id"]:
            err = t(req, "tx.err_grant_venture")
        elif vals["category"] == "venture_transfer" and not vals["venture_id"]:
            err = t(req, "tx.err_grant_venture")
        elif not vals["unit_id"] and not vals["venture_id"]:
            err = t(req, "tx.err_where")
        elif scope is not None and vals["unit_id"] not in scope:
            err = t(req, "tx.err_scope")
        elif vals["tx_date"][:7] < M.month_of() and db.q1("SELECT 1 FROM month_closes WHERE month=?", (vals["tx_date"][:7],)):
            err = t(req, "tx.err_closed")
        else:
            status = "posted"
            if vals["direction"] == "out":
                status = "pending"
            tid = db.ex("""INSERT INTO transactions(direction, amount, unit_id, venture_id, category, method, tx_date, note, status, client_id,
                           created_by, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                        (vals["direction"], vals["amount"], vals["unit_id"], vals["venture_id"], vals["category"], vals["method"], vals["tx_date"],
                         vals["note"], status, vals["client_id"], u["id"], db.now()))
            db.audit(u["id"], "Transaction", tid, None, vals)
            if vals["direction"] == "out":
                vg = bool(vals["venture_id"]) or vals["category"] in ("venture_transfer",) + M.NON_REVENUE
                kind = "venture_transfer" if vg else "payment"
                title = f'{t("uz", "cat." + vals["category"])}: {vals["note"] or ""}'.strip(": ")
                aid = approvals.create(kind, title, vals["amount"], u["id"], "transaction", tid, venture_or_grant=vg)
                db.ex("UPDATE transactions SET approval_id=? WHERE id=?", (aid, tid))
                appr = db.q1("SELECT * FROM approvals WHERE id=?", (aid,))
                if P.can_decide(u, appr) and P.rank(u) == 1:
                    approvals.decide(u, appr, True, t("uz", "appr.self_note"))
            raise Redirect(link(req, "/money?" + qs(month=vals["tx_date"][:7], ok="common.saved")))
    units = db.q("SELECT id, name FROM departments WHERE is_active=1 ORDER BY name")
    if scope is not None:
        units = [d for d in units if d["id"] in scope]
    ventures = db.q("SELECT id, name FROM ventures ORDER BY name")
    clients = db.q("SELECT id, name FROM clients ORDER BY name")
    cats = (f'<optgroup label="{esc(t(req, "tx.in"))}">{ui.opt_list([(c, t(req, "cat." + c)) for c in M.IN_CATS], vals["category"])}</optgroup>'
            f'<optgroup label="{esc(t(req, "tx.out"))}">{ui.opt_list([(c, t(req, "cat." + c)) for c in M.OUT_CATS], vals["category"])}</optgroup>')
    thr = money(P.approval_threshold())
    form = f"""<form method="post" class="card form">{ui.csrf_input(req)}
{f'<div class="flash err">{esc(err)}</div>' if err else ''}
<div class="g2">
{ui.field(t(req, "tx.direction"), f'<select name="direction">{ui.opt_list([("in", t(req, "tx.in")), ("out", t(req, "tx.out"))], vals["direction"])}</select>')}
{ui.field(t(req, "tx.amount") + " *", f'<input name="amount" type="number" min="1" step="1000" required value="{esc(vals["amount"])}">')}
{ui.field(t(req, "tx.category"), f'<select name="category">{cats}</select>', t(req, "tx.out_hint", n=thr))}
{ui.field(t(req, "tx.method"), f'<select name="method">{ui.opt_list([(m, t(req, "paym." + m)) for m in M.METHODS], vals["method"])}</select>')}
{ui.field(t(req, "tx.date"), f'<input name="date" type="date" required max="{db.today()}" value="{esc(vals["tx_date"])}">')}
{ui.field(t(req, "common.department"), f'<select name="unit">{ui.options(units, vals["unit_id"], empty="—")}</select>')}
{ui.field(t(req, "tx.venture"), f'<select name="venture">{ui.options(ventures, vals["venture_id"], empty="—")}</select>', t(req, "tx.venture_hint"))}
{ui.field(t(req, "client.name"), f'<select name="client">{ui.options(clients, vals["client_id"], empty="—")}</select>')}
</div>
{ui.field(t(req, "tx.note"), f'<input name="note" maxlength="300" value="{esc(vals["note"])}">')}
<div class="form-actions"><button class="btn">{esc(t(req, "common.save"))}</button></div></form>"""
    return ui.layout(req, t(req, "tx.new"), _tabs(req, "/money") + form)


@route("/money/close", methods=("POST",))
def close_month(req):
    u = req.user
    require(P.rank(u) == 1 or P.is_coo(u))
    m = M.prev_month(M.month_of())
    db.ex("INSERT OR IGNORE INTO month_closes(month, closed_by, closed_at) VALUES (?,?,?)", (m, u["id"], db.now()))
    db.audit(u["id"], "MonthClose", None, None, {"month": m})
    raise Redirect(link(req, "/money?ok=money.closed"))


# =====================================================================
#  TASDIQLAR
# =====================================================================
@route("/money/approvals")
def approvals_list(req):
    u = req.user
    require(P.can_request_money(u) or P.is_admin(u))
    mine = approvals.pending_for(u)
    rows = [a for a in db.q("SELECT * FROM approvals ORDER BY CASE status WHEN 'pending' THEN 0 ELSE 1 END, id DESC LIMIT 300")
            if P.can_view_approval(u, a)]

    def row(a):
        return [f'<a href="{esc(link(req, "/money/approvals/%d" % a["id"]))}">{esc(a["title"])}</a>', esc(t(req, "appr.kind." + a["kind"])),
                money(a["amount"]), esc(t(req, "appr.to." + a["approver"])), esc(_uname(a["requested_by"])),
                f'<span class="badge st-{esc(a["status"])}">{esc(t(req, "appr.st." + a["status"]))}</span>', esc(a["created_at"][:10])]
    hdr = [t(req, "appr.title"), t(req, "appr.kind"), t(req, "tx.amount"), t(req, "appr.approver"), t(req, "appr.requested_by"),
           t(req, "common.status"), t(req, "tx.date")]
    body = ui.card(t(req, "appr.for_me"), ui.table(hdr, [row(a) for a in mine]) or ui.empty(req, "appr.none"))
    body += ui.card(t(req, "appr.all"), ui.table(hdr, [row(a) for a in rows if a not in mine]) or ui.empty(req))
    thr = money(P.approval_threshold())
    note = f'<p class="muted">{esc(t(req, "appr.routing", n=thr))}</p>'
    act = f'<a class="btn" href="{esc(link(req, "/requests/new?" + qs(kind="money")))}">+ {esc(t(req, "appr.money_request"))}</a>' \
        if P.can_request_money(u) else ""
    return ui.layout(req, t(req, "money.tab.approvals"), _tabs(req, "/money/approvals") + note + body, act)


def _uname(uid):
    r = db.q1("SELECT full_name FROM users WHERE id=?", (uid,)) if uid else None
    return r["full_name"] if r else "—"


@route(r"/money/approvals/(?P<aid>\d+)", methods=("GET", "POST"))
def approval_detail(req, aid):
    u = req.user
    a = db.q1("SELECT * FROM approvals WHERE id=?", (int(aid),))
    if not a:
        raise HTTPError(404)
    require(P.can_view_approval(u, a))
    if req.method == "POST":
        require(P.can_decide(u, a))
        ok = req.f("decision") == "approve"
        approvals.decide(u, a, ok, req.f("note")[:300])
        raise Redirect(link(req, f"/money/approvals/{a['id']}?ok=common.saved"))
    link_ = ""
    if a["entity"] == "transaction":
        link_ = f'<a href="{esc(link(req, "/money"))}">{esc(t(req, "nav.money"))}</a>'
    elif a["entity"] == "deal":
        link_ = f'<a href="{esc(link(req, "/sales/deals/%d" % a["entity_id"]))}">{esc(t(req, "appr.open_deal"))}</a>'
    elif a["entity"] == "request":
        link_ = f'<a href="{esc(link(req, "/requests/%d" % a["entity_id"]))}">{esc(t(req, "appr.open_request"))}</a>'
    info = [[esc(t(req, "appr.kind")), esc(t(req, "appr.kind." + a["kind"]))], [esc(t(req, "tx.amount")), money(a["amount"])],
            [esc(t(req, "appr.approver")), esc(t(req, "appr.to." + a["approver"]))], [esc(t(req, "appr.requested_by")), esc(_uname(a["requested_by"]))],
            [esc(t(req, "common.status")), f'<span class="badge st-{esc(a["status"])}">{esc(t(req, "appr.st." + a["status"]))}</span>'],
            [esc(t(req, "appr.decided_by")), esc(_uname(a["decided_by"])) + (f' · {esc(a["decided_at"][:16])}' if a["decided_at"] else "")],
            [esc(t(req, "tx.note")), esc(a["note"] or "—")], ["", link_]]
    form = ""
    if P.can_decide(u, a):
        form = (f'<form method="post" class="card form">{ui.csrf_input(req)}'
                f'{ui.field(t(req, "appr.comment"), "<input name=note maxlength=300>")}'
                f'<div class="form-actions"><button class="btn" name="decision" value="approve">✓ {esc(t(req, "appr.approve"))}</button>'
                f'<button class="btn ghost danger" name="decision" value="reject">✕ {esc(t(req, "appr.reject"))}</button></div></form>')
    elif P.is_admin(u) and a["status"] == "pending":
        form = f'<p class="muted">{esc(t(req, "appr.admin_no"))}</p>'
    return ui.layout(req, a["title"], _tabs(req, "/money/approvals") + ui.card("", ui.table(["", ""], info, "kv")) + form)


# =====================================================================
#  MOLIYA QOIDALARI va P&L
# =====================================================================
def rules_html(req, month=None):
    out = []
    for key, ok, val, lim in M.finance_rules(month):
        cls = "na" if ok is None else ("good" if ok else "bad")
        out.append(f'<div class="rule {cls}"><i></i><div><b>{esc(t(req, "rule." + key))}</b><small>{esc(t(req, "rule.limit"))}: {esc(lim)}</small></div>'
                   f'<span>{esc(val)}</span></div>')
    return f'<div class="rules">{"".join(out)}</div>'


@route("/money/rules")
def rules_page(req):
    u = req.user
    require(P.can_view_money(u))
    month = M.month_of()
    rows = M.pnl(month)
    tbl = ui.table([t(req, "pnl.unit"), t(req, "pnl.type"), t(req, "money.revenue"), t(req, "money.spend"), t(req, "pnl.result")],
                   [[f'<span class="dchip" style="--c:{esc(c)}"><i></i>{esc(n)}</span>', esc(t(req, "unit." + ty)) + f' · {esc(t(req, "pnlk." + pk))}',
                     money(i), money(o), f'<b class="{"pos" if i - o >= 0 else "neg"}">{money(i - o)}</b>'] for n, ty, pk, i, o, r, c in rows])
    body = ui.card(t(req, "money.rules_title"), rules_html(req)) + ui.card(t(req, "pnl.title", m=month), tbl or ui.empty(req))
    return ui.layout(req, t(req, "money.tab.rules"), _tabs(req, "/money/rules") + body)


# =====================================================================
#  KENGASH PANELI
# =====================================================================
def _seat_tiles(req, u, period):
    tiles = []
    for s in db.q("""SELECT s.*, x.full_name owner FROM seats s LEFT JOIN users x ON x.id=s.owner_id
                     WHERE s.status!='reserve' ORDER BY s.position"""):
        if not P.can_view_kpi(u, s):
            continue
        k = db.q1("SELECT * FROM kpis WHERE seat_id=? AND period=?", (s["id"], period))
        if k and k["target"]:
            pct = round(k["actual"] / k["target"] * 100)
            cls = "good" if pct >= 100 else ("warn" if pct >= 70 else "bad")
            val = f'<b>{pct}%</b><small>{k["actual"]:g} / {k["target"]:g}</small>'
        else:
            cls, val = "na", f'<b>—</b><small>{esc(t(req, "kpi.no_target"))}</small>'
        tiles.append(f'<a class="nstile {cls}" href="{esc(link(req, "/org/seats/%d" % s["id"]))}"><span>{esc(s["name"])}</span>'
                     f'<em>{esc(s["north_star"] or "—")}</em>{val}</a>')
    return "".join(tiles)


def missing_reports():
    """Topshirilmagan hisobotlar: COO kunlik (kecha), boshliqlar haftalik (o'tgan hafta)."""
    out = []
    today = date.fromisoformat(db.today())
    y = today - timedelta(days=1)
    coo = db.q1("SELECT s.owner_id, x.full_name FROM seats s JOIN users x ON x.id=s.owner_id WHERE s.code='coo'")
    if coo and y.weekday() < 5 and not db.q1("SELECT 1 FROM report_forms WHERE kind='daily' AND user_id=? AND period=?",
                                            (coo["owner_id"], y.isoformat())):
        out.append(("daily", coo["owner_id"], coo["full_name"], y.isoformat()))
    week = _week(today - timedelta(days=7))
    for s in db.q("""SELECT DISTINCT s.owner_id, x.full_name FROM seats s JOIN users x ON x.id=s.owner_id
                     WHERE s.rank=2 AND s.code!='coo' AND x.is_active=1"""):
        if not db.q1("SELECT 1 FROM report_forms WHERE kind='weekly' AND user_id=? AND period=?", (s["owner_id"], week)):
            out.append(("weekly", s["owner_id"], s["full_name"], week))
    return out


def _week(d):
    y, w, _ = d.isocalendar()
    return f"{y}-W{w:02d}"


@route("/council")
def council(req):
    u = req.user
    require(P.can_view_council(u))
    month = M.month_of()
    rev, target = M.revenue(month), M.target_sum()
    pct = round(rev / target * 100) if target else 0
    rec = M.recurring(month)
    rec_share = round(rec / rev * 100) if rev else 0
    rec_t = M.setting_f("recurring_target_pct", 40)
    bal, rw = M.balance(), M.runway_months()
    active_ret = db.q1("SELECT COUNT(*) c FROM retainers WHERE status='active'")["c"]
    founder_view = P.rank(u) == 1 and req.query.get("all") != "1"
    tiles = (f'<div class="ctile hero"><small>{esc(t(req, "council.active_retainers"))}</small><b>{active_ret}</b>'
             f'<span>MRR {money(M.mrr())}</span></div>'
             f'<div class="ctile"><small>{esc(t(req, "council.revenue"))}</small><b>{money(rev)}</b>'
             f'<div class="bar"><i style="width:{min(pct, 100)}%"></i></div><span>{pct}% · {esc(t(req, "council.target"))} {money(target)}</span></div>'
             f'<div class="ctile {"good" if rec_share >= rec_t else "warn"}"><small>{esc(t(req, "council.recurring"))}</small><b>{rec_share}%</b>'
             f'<span>{esc(t(req, "council.target"))} {rec_t:g}%+</span></div>'
             f'<div class="ctile"><small>{esc(t(req, "council.cash"))}</small><b>{money(bal)}</b>'
             f'<span>{esc(t(req, "money.runway", n="—" if rw is None else f"{rw:g}"))}</span></div>')
    # Voronka
    funnel = []
    for st in ("new", "contact", "proposal", "negotiation", "won"):
        r = db.q1("SELECT COUNT(*) c, COALESCE(SUM(value),0) v FROM deals WHERE stage=?", (st,))
        funnel.append((st, r["c"], r["v"]))
    mx = max([f[1] for f in funnel] + [1])
    fun_html = "".join(f'<div class="fstep"><span>{esc(t(req, "deal.st." + s))}</span><div><i style="width:{c / mx * 100:.0f}%"></i></div>'
                       f'<b>{c}</b><small>{money(v)}</small></div>' for s, c, v in funnel)
    top = db.q("""SELECT d.*, c.name cname FROM deals d LEFT JOIN clients c ON c.id=d.client_id
                  WHERE d.stage IN ('new','contact','proposal','negotiation') ORDER BY d.value DESC LIMIT 5""")
    top_html = ui.table([t(req, "deal.title"), t(req, "deal.stage"), t(req, "deal.value")],
                        [[f'<a href="{esc(link(req, "/sales/deals/%d" % d["id"]))}">{esc(d["title"])}</a>', esc(t(req, "deal.st." + d["stage"])),
                          money(d["value"])] for d in top])
    # Tasdiqlar
    pend = db.q("SELECT * FROM approvals WHERE status='pending' ORDER BY amount DESC")
    if founder_view:
        pend = [a for a in pend if a["approver"] == "founder"]
    ap_html = ui.table([t(req, "appr.title"), t(req, "tx.amount"), t(req, "appr.approver")],
                       [[f'<a href="{esc(link(req, "/money/approvals/%d" % a["id"]))}">{esc(a["title"])}</a>', money(a["amount"]),
                         esc(t(req, "appr.to." + a["approver"]))] for a in pend])
    miss = missing_reports()
    miss_html = ui.table([t(req, "rep.form"), t(req, "user.name"), t(req, "rep.period")],
                         [[esc(t(req, "rep.kind." + k)), esc(n), esc(p)] for k, _, n, p in miss])
    blocks = ""
    if founder_view:
        # Asoschi ko'rinishi: faqat chegaradan yuqori tasdiqlar, venture pul ko'chirishlari, o'rin o'zgarishlari, venture ko'riklari
        since = (date.fromisoformat(db.today()) - timedelta(days=14)).isoformat()
        seat_ch = db.q("""SELECT a.*, x.full_name FROM audit_log a LEFT JOIN users x ON x.id=a.actor_id
                          WHERE a.entity='Seat' AND a.created_at >= ? ORDER BY a.id DESC LIMIT 10""", (since,))
        reviews = db.q("""SELECT v.* FROM ventures v WHERE v.venture_class IN ('core','showcase')
                          AND (v.last_review IS NULL OR v.last_review < ?) ORDER BY v.name""",
                       ((date.fromisoformat(db.today()) - timedelta(days=90)).isoformat(),))
        blocks = (ui.card(t(req, "council.founder_appr"), ap_html or ui.empty(req, "appr.none"))
                  + ui.card(t(req, "council.seat_changes"), ui.table([t(req, "tx.date"), t(req, "user.name"), ""],
                            [[esc(a["created_at"][:10]), esc(a["full_name"] or "—"), esc(t(req, "council.seat_changed"))] for a in seat_ch])
                            or ui.empty(req))
                  + ui.card(t(req, "council.reviews_due"), ui.table([t(req, "venture.name"), t(req, "venture.class"), t(req, "venture.last_review")],
                            [[f'<a href="{esc(link(req, "/ventures/%d" % v["id"]))}">{esc(v["name"])}</a>', esc(t(req, "vclass." + v["venture_class"])),
                              esc(v["last_review"] or "—")] for v in reviews]) or ui.empty(req)))
        toggle = f'<a class="btn ghost" href="{esc(link(req, "/council?all=1"))}">{esc(t(req, "council.show_all"))}</a>'
        body = f'<p class="lead">{esc(t(req, "council.founder_note"))}</p><div class="ctiles">{tiles}</div>' + blocks
        return ui.layout(req, t(req, "nav.council"), body, toggle)
    body = (f'<div class="ctiles">{tiles}</div>'
            + f'<div class="cols"><div>{ui.card(t(req, "council.funnel"), fun_html)}{ui.card(t(req, "council.top_deals"), top_html or ui.empty(req))}</div>'
            f'<div>{ui.card(t(req, "council.pending_appr"), ap_html or ui.empty(req, "appr.none"))}'
            f'{ui.card(t(req, "council.missing_reports"), miss_html or ui.empty(req, "rep.all_in"))}'
            f'{ui.card(t(req, "money.rules_title"), rules_html(req))}</div></div>'
            + ui.card(t(req, "council.north_stars", m=month), f'<div class="nsgrid">{_seat_tiles(req, u, month)}</div>'))
    act = f'<a class="btn" href="{esc(link(req, "/council/reports"))}">{esc(t(req, "rep.forms"))}</a>'
    if P.rank(u) == 1:
        act = f'<a class="btn ghost" href="{esc(link(req, "/council"))}">{esc(t(req, "council.founder_view"))}</a> ' + act
    return ui.layout(req, t(req, "nav.council"), body, act)


# =====================================================================
#  HISOBOT SHAKLLARI: kunlik (COO -> Asoschi), haftalik (boshliq -> COO)
# =====================================================================
DAILY = ("cash_in", "cash_out", "deals_closed", "blockers", "pending_decisions")
WEEKLY = ("north_star", "done", "next", "risk")


@route("/council/reports", methods=("GET", "POST"))
def report_forms(req):
    u = req.user
    require(P.can_view_council(u) or P.weekly_report_due(u) or P.daily_report_due(u))
    today = date.fromisoformat(db.today())
    kind = req.query.get("kind") or req.f("kind") or ("daily" if P.daily_report_due(u) else "weekly")
    if kind not in ("daily", "weekly"):
        kind = "weekly"
    period = today.isoformat() if kind == "daily" else _week(today)
    can_submit = (kind == "daily" and P.daily_report_due(u)) or (kind == "weekly" and (P.weekly_report_due(u) or P.rank(u) == 2))
    err = ""
    if req.method == "POST":
        require(can_submit)
        fields = DAILY if kind == "daily" else WEEKLY
        body = {f: req.f(f)[:2000] for f in fields}
        if not any(body.values()):
            err = t(req, "err.invalid")
        else:
            db.ex("""INSERT INTO report_forms(kind, user_id, period, body, created_at) VALUES (?,?,?,?,?)
                     ON CONFLICT(kind, user_id, period) DO UPDATE SET body=excluded.body, created_at=excluded.created_at""",
                  (kind, u["id"], period, json.dumps(body, ensure_ascii=False), db.now()))
            db.audit(u["id"], "ReportForm", None, None, {"kind": kind, "period": period})
            raise Redirect(link(req, "/council/reports?" + qs(kind=kind, ok="rep.sent")))
    mine = db.q1("SELECT * FROM report_forms WHERE kind=? AND user_id=? AND period=?", (kind, u["id"], period))
    cur = json.loads(mine["body"]) if mine else {}
    if kind == "daily" and not cur:
        cur = {"cash_in": money(db.q1("SELECT COALESCE(SUM(amount),0) s FROM transactions WHERE direction='in' AND tx_date=?", (period,))["s"]),
               "cash_out": money(db.q1("SELECT COALESCE(SUM(amount),0) s FROM transactions WHERE direction='out' AND tx_date=?", (period,))["s"]),
               "deals_closed": ", ".join(d["title"] for d in db.q("SELECT title FROM deals WHERE stage='won' AND close_date=?", (period,)))}
    tabs = '<div class="tabs">' + "".join(
        f'<a class="{"on" if k == kind else ""}" href="{esc(link(req, "/council/reports?" + qs(kind=k)))}">{esc(t(req, "rep.kind." + k))}</a>'
        for k in ("daily", "weekly")) + "</div>"
    form = ""
    if can_submit:
        fields = DAILY if kind == "daily" else WEEKLY
        err_html = f'<div class="flash err">{esc(err)}</div>' if err else ""
        inputs = "".join(ui.field(t(req, f"rep.f.{f}"), f'<textarea name="{f}" rows="{3 if f in ("done", "next", "blockers") else 2}">'
                                  f'{esc(cur.get(f, ""))}</textarea>') for f in fields)
        form = (f'<form method="post" class="card form">{ui.csrf_input(req)}<input type="hidden" name="kind" value="{kind}">'
                f'{err_html}<p class="muted">{esc(t(req, "rep.to_" + kind))} · {esc(period)}</p>'
                f'{inputs}<div class="form-actions"><button class="btn">{esc(t(req, "rep.submit"))}</button></div></form>')
    lst = ""
    if P.can_view_council(u):
        rows = db.q("""SELECT r.*, x.full_name FROM report_forms r JOIN users x ON x.id=r.user_id WHERE r.kind=?
                       ORDER BY r.period DESC, r.id DESC LIMIT 40""", (kind,))
        items = []
        for r in rows:
            b = json.loads(r["body"])
            items.append(f'<details class="repitem"><summary><b>{esc(r["full_name"])}</b> · {esc(r["period"])}</summary>'
                         + "".join(f'<p><small>{esc(t(req, "rep.f." + k))}</small><br>{esc(v)}</p>' for k, v in b.items() if v) + "</details>")
        lst = ui.card(t(req, "rep.received"), "".join(items) or ui.empty(req))
    return ui.layout(req, t(req, "rep.forms"), tabs + form + lst)
