"""Savdo (v2): lidlar, bitimlar (voronka), mijozlar, paketlar va narxlar; Retainerlar (oylik to'lov, MRR, churn, hisob-faktura).

Qoidalar:
- Paketlar va narxlarni faqat Asoschi o'zgartiradi.
- Chegirma limitidan oshgan yoki marjasi chegaradan past bitim avtomatik Asoschi tasdig'iga ketadi;
  tasdiqlanmaguncha "Yutildi" bosqichiga o'tmaydi.
- Yangi lid kelganda mas'ulga bildirishnoma va Telegram xabar.
"""
from . import approvals, db, money as M, perms_v2 as P, ui
from .i18n import t
from .perms import require
from .web import HTTPError, Redirect, esc, link, money, qs, route, valid_date

LEAD_SOURCES = ("site", "telegram", "instagram", "call", "olx", "other")
LEAD_STAGES = ("new", "contacted", "qualified", "converted", "lost")
OFFERS = ("website", "crm", "retainer", "other")
DEAL_STAGES = ("new", "contact", "proposal", "negotiation", "won", "lost")
OPEN_STAGES = ("new", "contact", "proposal", "negotiation")
CLIENT_ST = ("active", "paused", "lost")
RET_ST = ("active", "paused", "stopped")


def _tabs(req, active):
    u = req.user
    items = [("/sales", "sales.tab.pipeline"), ("/sales/leads", "sales.tab.leads"), ("/sales/clients", "sales.tab.clients"),
             ("/sales/packages", "sales.tab.packages")]
    if P.can_view_retainers(u):
        items.append(("/retainers", "nav.retainers"))
    return '<div class="tabs">' + "".join(
        f'<a class="{"on" if h == active else ""}" href="{esc(link(req, h))}">{esc(t(req, k))}</a>' for h, k in items) + "</div>"


def _users_opts(sel=None, empty=None):
    rows = db.q("SELECT id, full_name AS name FROM users WHERE is_active=1 AND role!='admin' ORDER BY full_name")
    return ui.options(rows, sel, empty=empty)


def _units_opts(sel=None, empty=None):
    rows = ui.form_depts()
    return ui.options(rows, sel, empty=empty)


def _name(uid):
    r = db.q1("SELECT full_name FROM users WHERE id=?", (uid,)) if uid else None
    return r["full_name"] if r else "—"


def _badge(req, prefix, val):
    return f'<span class="badge st-{esc(val)}">{esc(t(req, prefix + val))}</span>'


def _primary_unit(u):
    r = db.q1("SELECT department_id FROM memberships WHERE user_id=? ORDER BY is_primary DESC LIMIT 1", (u["id"],))
    return r["department_id"] if r else None


# =====================================================================
#  VORONKA (bitimlar)
# =====================================================================
@route("/sales")
def pipeline(req):
    u = req.user
    require(P.can_view_sales(u))
    deals = [d for d in db.q("""SELECT d.*, c.name cname FROM deals d LEFT JOIN clients c ON c.id=d.client_id
                                ORDER BY d.value DESC""") if P.sees_deal(u, d)]
    month = M.month_of()
    won_m = [d for d in deals if d["stage"] == "won" and (d["close_date"] or "")[:7] == month]
    open_ = [d for d in deals if d["stage"] in OPEN_STAGES]
    closed = [d for d in deals if d["stage"] in ("won", "lost")]
    conv = round(sum(1 for d in closed if d["stage"] == "won") / len(closed) * 100) if closed else 0
    stats = (ui.stat(t(req, "sales.open_value"), money(sum(d["value"] for d in open_)), t(req, "sales.n_deals", n=len(open_)))
             + ui.stat(t(req, "sales.won_month"), money(sum(d["value"] for d in won_m)), t(req, "sales.n_deals", n=len(won_m)))
             + ui.stat(t(req, "sales.conversion"), f"{conv}%"))
    cols = []
    for st in DEAL_STAGES:
        items = [d for d in deals if d["stage"] == st]
        cards = "".join(
            f'<a class="dealc" href="{esc(link(req, "/sales/deals/%d" % d["id"]))}"><b>{esc(d["title"])}</b>'
            f'<small>{esc(d["cname"] or "—")} · {esc(t(req, "offer." + d["offer"]))}</small>'
            f'<span>{money(d["value"])}{" ⏳" if d["approval_id"] and _appr_pending(d["approval_id"]) else ""}</span></a>' for d in items)
        cols.append(f'<section class="pcol ps-{st}"><header><h3>{esc(t(req, "deal.st." + st))}</h3><b>{len(items)}</b></header>'
                    f'<small class="muted">{money(sum(d["value"] for d in items))}</small>{cards}</section>')
    act = f'<a class="btn" href="{esc(link(req, "/sales/deals/new"))}">+ {esc(t(req, "deal.new"))}</a>' if not P.is_admin(u) else ""
    body = _tabs(req, "/sales") + f'<div class="stats">{stats}</div><div class="pipe">{"".join(cols)}</div>'
    return ui.layout(req, t(req, "nav.sales"), body, act)


def _limits_text(req):
    d = f'{M.setting_f("discount_limit_pct", 10):g}'
    p = f'{M.setting_f("margin_min_project", 50):g}'
    r = f'{M.setting_f("margin_min_retainer", 60):g}'
    return t(req, "deal.limits", d=d, p=p, r=r)


def _appr_pending(aid):
    r = db.q1("SELECT status FROM approvals WHERE id=?", (aid,))
    return bool(r) and r["status"] == "pending"


def _deal_needs_approval(d):
    """Chegirma limitidan oshsa yoki marja chegaradan past bo'lsa - Asoschi tasdig'i kerak."""
    reasons = []
    if d["discount_pct"] > M.setting_f("discount_limit_pct", 10):
        reasons.append("discount")
    lim = M.setting_f("margin_min_retainer", 60) if d["offer"] == "retainer" else M.setting_f("margin_min_project", 50)
    if d["margin_pct"] < lim:
        reasons.append("margin")
    return reasons


@route("/sales/deals/new", methods=("GET", "POST"))
@route(r"/sales/deals/(?P<did>\d+)", methods=("GET", "POST"))
def deal_edit(req, did=None):
    u = req.user
    require(P.can_view_sales(u))
    d = db.row_dict(db.q1("SELECT * FROM deals WHERE id=?", (int(did),))) if did else None
    if did and not d:
        raise HTTPError(404)
    if d:
        require(P.sees_deal(u, d))
    can_edit = (P.can_edit_deal(u, d) if d else not P.is_admin(u))
    err = ""
    if req.method == "POST":
        require(can_edit)
        pkg = db.q1("SELECT * FROM packages WHERE id=? AND is_active=1", (req.fi("package") or 0,))
        data = {"title": req.f("title")[:160], "client_id": req.fi("client"), "offer": req.f("offer"),
                "package_id": pkg["id"] if pkg else None, "value": max(0.0, req.ff("value", 0)),
                "discount_pct": min(100.0, max(0.0, req.ff("discount", 0))), "margin_pct": min(100.0, max(-100.0, req.ff("margin", 0))),
                "stage": req.f("stage"), "close_date": req.f("close_date") or None,
                "owner_id": req.fi("owner") or u["id"], "unit_id": req.fi("unit") or _primary_unit(u)}
        if pkg and not data["value"]:
            data["value"] = pkg["price"] * (1 - data["discount_pct"] / 100)
        if not data["title"] or data["offer"] not in OFFERS or data["stage"] not in DEAL_STAGES:
            err = t(req, "err.invalid")
        elif data["close_date"] and not valid_date(data["close_date"]):
            err = t(req, "err.date")
        elif data["client_id"] and not db.q1("SELECT 1 FROM clients WHERE id=?", (data["client_id"],)):
            err = t(req, "err.invalid")
        elif P.sales_scope(u) == "own" and data["owner_id"] != u["id"]:
            err = t(req, "sales.err_owner")
        else:
            reasons = _deal_needs_approval(data)
            appr_id = d["approval_id"] if d else None
            appr = db.q1("SELECT * FROM approvals WHERE id=?", (appr_id,)) if appr_id else None
            if reasons and (not appr or appr["status"] == "rejected" or
                            (d and (d["discount_pct"], d["margin_pct"]) != (data["discount_pct"], data["margin_pct"]))):
                appr = None  # shartlar o'zgardi - yangi tasdiq
            if data["stage"] == "won" and reasons and not (appr and appr["status"] == "approved"):
                if not appr:
                    data["stage"] = d["stage"] if d and d["stage"] != "won" else "negotiation"
                else:
                    err = t(req, "deal.err_needs_approval")
            if not err:
                now = db.now()
                if data["stage"] == "won" and not data["close_date"]:
                    data["close_date"] = db.today()
                if d:
                    db.ex("""UPDATE deals SET title=?, client_id=?, offer=?, package_id=?, value=?, discount_pct=?, margin_pct=?, stage=?,
                             close_date=?, owner_id=?, unit_id=?, updated_at=? WHERE id=?""", (*data.values(), now, d["id"]))
                    db.audit(u["id"], "Deal", d["id"], d, data)
                    did = d["id"]
                else:
                    did = db.ex("""INSERT INTO deals(title, client_id, offer, package_id, value, discount_pct, margin_pct, stage, close_date,
                                   owner_id, unit_id, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""", (*data.values(), now, now))
                    db.audit(u["id"], "Deal", did, None, data)
                if reasons and not appr:
                    kind = "discount" if "discount" in reasons else "margin"
                    aid = approvals.create(kind, t("uz", "deal.appr_title", title=data["title"], d=f'{data["discount_pct"]:g}',
                                                   m=f'{data["margin_pct"]:g}'), data["value"], u["id"], "deal", did)
                    db.ex("UPDATE deals SET approval_id=? WHERE id=?", (aid, did))
                elif not reasons and appr_id:
                    db.ex("UPDATE deals SET approval_id=NULL WHERE id=?", (did,))
                if data["owner_id"] != u["id"] and (not d or d["owner_id"] != data["owner_id"]):
                    db.notify(data["owner_id"], f"Bitim sizga biriktirildi: {data['title']}", f"/sales/deals/{did}")
                raise Redirect(link(req, f"/sales/deals/{did}?ok=common.saved"))
        d = {**(d or {}), **data}
    d = d or {"title": "", "client_id": req.fi("client") if req.method == "GET" else None, "offer": "website", "package_id": None,
              "value": 0, "discount_pct": 0, "margin_pct": 50, "stage": "new", "close_date": "", "owner_id": u["id"],
              "unit_id": _primary_unit(u), "approval_id": None, "id": None}
    clients = db.q("SELECT id, name FROM clients ORDER BY name")
    pkgs = db.q("SELECT id, name || ' — ' || CAST(CAST(price AS INTEGER) AS TEXT) AS name FROM packages WHERE is_active=1 ORDER BY name")
    dis = "" if can_edit else " disabled"
    reasons = _deal_needs_approval(d)
    appr_html = ""
    if d.get("approval_id"):
        a = db.q1("SELECT * FROM approvals WHERE id=?", (d["approval_id"],))
        if a:
            appr_html = (f'<div class="flash {"ok" if a["status"] == "approved" else "warn"}">{esc(t(req, "deal.appr_state"))}: '
                         f'<a href="{esc(link(req, "/money/approvals/%d" % a["id"]))}">{esc(t(req, "appr.st." + a["status"]))}</a></div>')
    elif reasons and d.get("id"):
        appr_html = f'<div class="flash warn">{esc(t(req, "deal.needs_approval"))}</div>'
    lim = _limits_text(req)
    form = f"""<form method="post" class="card form">{ui.csrf_input(req)}
{f'<div class="flash err">{esc(err)}</div>' if err else ''}{appr_html}
<div class="g2">
{ui.field(t(req, "deal.title") + " *", f'<input name="title" required maxlength="160" value="{esc(d["title"])}"{dis}>')}
{ui.field(t(req, "deal.client"), f'<select name="client"{dis}>{ui.options(clients, d["client_id"], empty="—")}</select>',
          t(req, "deal.client_hint"))}
{ui.field(t(req, "deal.offer"), f'<select name="offer"{dis}>{ui.opt_list([(o, t(req, "offer." + o)) for o in OFFERS], d["offer"])}</select>')}
{ui.field(t(req, "deal.package"), f'<select name="package"{dis}>{ui.options(pkgs, d["package_id"], empty="—")}</select>')}
{ui.field(t(req, "deal.value"), f'<input name="value" type="number" min="0" step="10000" value="{int(d["value"] or 0)}"{dis}>')}
{ui.field(t(req, "deal.discount"), f'<input name="discount" type="number" min="0" max="100" step="0.5" value="{d["discount_pct"]:g}"{dis}>')}
{ui.field(t(req, "deal.margin"), f'<input name="margin" type="number" min="-100" max="100" step="0.5" value="{d["margin_pct"]:g}"{dis}>', lim)}
{ui.field(t(req, "deal.stage"), f'<select name="stage"{dis}>{ui.opt_list([(s, t(req, "deal.st." + s)) for s in DEAL_STAGES], d["stage"])}</select>')}
{ui.field(t(req, "deal.close_date"), f'<input name="close_date" type="date" value="{esc(d["close_date"] or "")}"{dis}>')}
{ui.field(t(req, "sales.owner"), f'<select name="owner"{dis}>{_users_opts(d["owner_id"])}</select>')}
{ui.field(t(req, "common.department"), f'<select name="unit"{dis}>{_units_opts(d["unit_id"], empty="—")}</select>')}
</div>
{f'<div class="form-actions"><button class="btn">{esc(t(req, "common.save"))}</button></div>' if can_edit else ''}
</form>"""
    extra = ""
    if d.get("id") and d["stage"] == "won" and d["offer"] == "retainer" and not db.q1("SELECT 1 FROM retainers WHERE deal_id=?", (d["id"],)) \
            and P.can_edit_retainers(u):
        extra = (f'<p><a class="btn ghost" href="{esc(link(req, "/retainers/new?" + qs(deal=d["id"])))}">'
                 f'+ {esc(t(req, "ret.from_deal"))}</a></p>')
    title = d["title"] if d.get("id") else t(req, "deal.new")
    return ui.layout(req, title, _tabs(req, "/sales") + form + extra)


# =====================================================================
#  LIDLAR
# =====================================================================
@route("/sales/leads")
def leads(req):
    u = req.user
    require(P.can_view_sales(u))
    stage = req.query.get("stage") if req.query.get("stage") in LEAD_STAGES else ""
    rows = [x for x in db.q("SELECT * FROM leads ORDER BY id DESC") if P.sees_lead(u, x) and (not stage or x["stage"] == stage)]
    filt = (f'<form class="filters" method="get"><select name="stage" data-autosubmit>'
            f'{ui.opt_list([("", t(req, "common.all"))] + [(s, t(req, "lead.st." + s)) for s in LEAD_STAGES], stage)}</select></form>')
    tbl = ui.table([t(req, "lead.contact"), t(req, "lead.source"), t(req, "lead.need"), t(req, "sales.owner"), t(req, "deal.value"),
                    t(req, "lead.stage"), ""],
                   [[esc(x["contact"]), esc(t(req, "src." + x["source"])), esc(x["need"][:80]), esc(_name(x["owner_id"])), money(x["value"]),
                     _badge(req, "lead.st.", x["stage"]), f'<a class="btn sm ghost" href="{esc(link(req, "/sales/leads/%d" % x["id"]))}">'
                     f'{esc(t(req, "common.open"))}</a>'] for x in rows])
    act = f'<a class="btn" href="{esc(link(req, "/sales/leads/new"))}">+ {esc(t(req, "lead.new"))}</a>' if not P.is_admin(u) else ""
    return ui.layout(req, t(req, "sales.tab.leads"), _tabs(req, "/sales/leads") + filt + (tbl or ui.empty(req)), act)


@route("/sales/leads/new", methods=("GET", "POST"))
@route(r"/sales/leads/(?P<lid>\d+)", methods=("GET", "POST"))
def lead_edit(req, lid=None):
    u = req.user
    require(P.can_view_sales(u))
    x = db.row_dict(db.q1("SELECT * FROM leads WHERE id=?", (int(lid),))) if lid else None
    if lid and not x:
        raise HTTPError(404)
    if x:
        require(P.sees_lead(u, x))
    can_edit = not P.is_admin(u)
    err = ""
    if req.method == "POST":
        require(can_edit)
        if req.f("action") == "convert" and x and x["stage"] != "converted":
            cid = db.ex("INSERT INTO clients(name, contacts, owner_id, created_at) VALUES (?,?,?,?)",
                        (x["contact"][:120], x["contact"], x["owner_id"] or u["id"], db.now()))
            now = db.now()
            did = db.ex("""INSERT INTO deals(title, client_id, offer, value, margin_pct, stage, owner_id, unit_id, created_at, updated_at)
                           VALUES (?,?,?,?,?,?,?,?,?,?)""", (f'{x["contact"][:80]}: {x["need"][:60]}' if x["need"] else x["contact"][:120],
                                                            cid, "other", x["value"], 50, "contact", x["owner_id"] or u["id"],
                                                            x["unit_id"], now, now))
            db.ex("UPDATE leads SET stage='converted', deal_id=? WHERE id=?", (did, x["id"]))
            db.audit(u["id"], "Lead", x["id"], {"stage": x["stage"]}, {"stage": "converted", "deal_id": did})
            raise Redirect(link(req, f"/sales/deals/{did}?ok=lead.converted"))
        data = {"source": req.f("source"), "contact": req.f("contact")[:200], "need": req.f("need")[:1000],
                "owner_id": req.fi("owner") or u["id"], "stage": req.f("stage") or "new", "value": max(0.0, req.ff("value", 0)),
                "unit_id": req.fi("unit") or _primary_unit(u)}
        if data["source"] not in LEAD_SOURCES or not data["contact"] or data["stage"] not in LEAD_STAGES:
            err = t(req, "err.invalid")
        elif P.sales_scope(u) == "own" and data["owner_id"] != u["id"]:
            err = t(req, "sales.err_owner")
        else:
            if x:
                db.ex("UPDATE leads SET source=?, contact=?, need=?, owner_id=?, stage=?, value=?, unit_id=? WHERE id=?",
                      (*data.values(), x["id"]))
                db.audit(u["id"], "Lead", x["id"], x, data)
                lid = x["id"]
            else:
                lid = db.ex("""INSERT INTO leads(source, contact, need, owner_id, stage, value, unit_id, created_by, created_at)
                               VALUES (?,?,?,?,?,?,?,?,?)""", (*data.values(), u["id"], db.now()))
                db.audit(u["id"], "Lead", lid, None, data)
            if data["owner_id"] and (not x or x["owner_id"] != data["owner_id"]):
                db.notify(data["owner_id"], f"Yangi lid: {data['contact']}", f"/sales/leads/{lid}",
                          tg_text=f"Yangi lid: {data['contact']} ({t('uz', 'src.' + data['source'])})\n{data['need'][:300]}")
            raise Redirect(link(req, f"/sales/leads?ok=common.saved"))
        x = {**(x or {}), **data}
    x = x or {"source": "site", "contact": "", "need": "", "owner_id": u["id"], "stage": "new", "value": 0, "unit_id": _primary_unit(u),
              "id": None, "deal_id": None}
    conv = ""
    if x.get("id") and x["stage"] != "converted" and can_edit:
        conv = (f'<form method="post">{ui.csrf_input(req)}<input type="hidden" name="action" value="convert">'
                f'<button class="btn ghost">→ {esc(t(req, "lead.convert"))}</button></form>')
    elif x.get("deal_id"):
        conv = f'<a class="btn ghost" href="{esc(link(req, "/sales/deals/%d" % x["deal_id"]))}">{esc(t(req, "lead.open_deal"))}</a>'
    form = f"""<form method="post" class="card form">{ui.csrf_input(req)}
{f'<div class="flash err">{esc(err)}</div>' if err else ''}
<div class="g2">
{ui.field(t(req, "lead.source"), f'<select name="source">{ui.opt_list([(s, t(req, "src." + s)) for s in LEAD_SOURCES], x["source"])}</select>')}
{ui.field(t(req, "lead.contact") + " *", f'<input name="contact" required maxlength="200" value="{esc(x["contact"])}">')}
{ui.field(t(req, "lead.value"), f'<input name="value" type="number" min="0" step="10000" value="{int(x["value"] or 0)}">')}
{ui.field(t(req, "lead.stage"), f'<select name="stage">{ui.opt_list([(s, t(req, "lead.st." + s)) for s in LEAD_STAGES if s != "converted" or x["stage"] == "converted"], x["stage"])}</select>')}
{ui.field(t(req, "sales.owner"), f'<select name="owner">{_users_opts(x["owner_id"])}</select>', t(req, "lead.owner_hint"))}
{ui.field(t(req, "common.department"), f'<select name="unit">{_units_opts(x["unit_id"], empty="—")}</select>')}
</div>
{ui.field(t(req, "lead.need"), f'<textarea name="need" rows="3" maxlength="1000">{esc(x["need"])}</textarea>')}
<div class="form-actions"><button class="btn">{esc(t(req, "common.save"))}</button></div>
</form>"""
    return ui.layout(req, x["contact"] or t(req, "lead.new"), _tabs(req, "/sales/leads") + form + conv)


# =====================================================================
#  MIJOZLAR
# =====================================================================
def _client_visible(u, c):
    if P.sales_scope(u) == "all":
        return True
    deals = db.q("SELECT * FROM deals WHERE client_id=?", (c["id"],))
    return c["owner_id"] == u["id"] or any(P.sees_deal(u, d) for d in deals)


@route("/sales/clients")
def clients(req):
    u = req.user
    require(P.can_view_sales(u))
    rows = [c for c in db.q("""SELECT c.*, (SELECT COALESCE(SUM(monthly_fee),0) FROM retainers r WHERE r.client_id=c.id AND r.status='active') mrr,
                                (SELECT COUNT(*) FROM deals d WHERE d.client_id=c.id) n FROM clients c ORDER BY c.name""") if _client_visible(u, c)]
    tbl = ui.table([t(req, "client.name"), t(req, "client.contacts"), t(req, "client.mrr"), t(req, "sales.n_deals_h"), t(req, "common.status")],
                   [[f'<a href="{esc(link(req, "/sales/clients/%d" % c["id"]))}">{esc(c["name"])}</a>', esc(c["contacts"][:60]), money(c["mrr"]),
                     str(c["n"]), _badge(req, "client.st.", c["status"])] for c in rows])
    act = f'<a class="btn" href="{esc(link(req, "/sales/clients/new"))}">+ {esc(t(req, "client.new"))}</a>' if P.can_manage_clients(u) else ""
    return ui.layout(req, t(req, "sales.tab.clients"), _tabs(req, "/sales/clients") + (tbl or ui.empty(req)), act)


@route("/sales/clients/new", methods=("GET", "POST"))
@route(r"/sales/clients/(?P<cid>\d+)", methods=("GET", "POST"))
def client_edit(req, cid=None):
    u = req.user
    require(P.can_view_sales(u))
    c = db.row_dict(db.q1("SELECT * FROM clients WHERE id=?", (int(cid),))) if cid else None
    if cid and not c:
        raise HTTPError(404)
    if c:
        require(_client_visible(u, c))
    can_edit = P.can_manage_clients(u)
    err = ""
    if req.method == "POST":
        require(can_edit)
        data = {"name": req.f("name")[:120], "contacts": req.f("contacts")[:300], "status": req.f("status") or "active",
                "notes": req.f("notes")[:2000]}
        if not data["name"] or data["status"] not in CLIENT_ST:
            err = t(req, "err.invalid")
        else:
            if c:
                db.ex("UPDATE clients SET name=?, contacts=?, status=?, notes=? WHERE id=?", (*data.values(), c["id"]))
                db.audit(u["id"], "Client", c["id"], c, data)
                cid = c["id"]
            else:
                cid = db.ex("INSERT INTO clients(name, contacts, status, notes, owner_id, created_at) VALUES (?,?,?,?,?,?)",
                            (*data.values(), u["id"], db.now()))
                db.audit(u["id"], "Client", cid, None, data)
            raise Redirect(link(req, f"/sales/clients/{cid}?ok=common.saved"))
        c = {**(c or {}), **data}
    c = c or {"name": "", "contacts": "", "status": "active", "notes": "", "id": None}
    dis = "" if can_edit else " disabled"
    form = f"""<form method="post" class="card form">{ui.csrf_input(req)}
{f'<div class="flash err">{esc(err)}</div>' if err else ''}
<div class="g2">
{ui.field(t(req, "client.name") + " *", f'<input name="name" required maxlength="120" value="{esc(c["name"])}"{dis}>')}
{ui.field(t(req, "client.contacts"), f'<input name="contacts" maxlength="300" value="{esc(c["contacts"])}"{dis}>')}
{ui.field(t(req, "common.status"), f'<select name="status"{dis}>{ui.opt_list([(s, t(req, "client.st." + s)) for s in CLIENT_ST], c["status"])}</select>')}
</div>
{ui.field(t(req, "client.notes"), f'<textarea name="notes" rows="3"{dis}>{esc(c["notes"])}</textarea>')}
{f'<div class="form-actions"><button class="btn">{esc(t(req, "common.save"))}</button></div>' if can_edit else ''}
</form>"""
    side = ""
    if c.get("id"):
        deals = [d for d in db.q("SELECT * FROM deals WHERE client_id=? ORDER BY id DESC", (c["id"],)) if P.sees_deal(u, d)]
        rets = db.q("SELECT * FROM retainers WHERE client_id=? ORDER BY id DESC", (c["id"],))
        pays = db.q("SELECT * FROM transactions WHERE client_id=? OR retainer_id IN (SELECT id FROM retainers WHERE client_id=?) ORDER BY tx_date DESC",
                    (c["id"], c["id"])) if P.can_view_money(u) else []
        mrr = sum(r["monthly_fee"] for r in rets if r["status"] == "active")
        services = sorted({t(req, "offer." + d["offer"]) for d in deals if d["stage"] == "won"})
        margin = ""
        if P.can_view_money(u):
            # Marja: mijozdan kelgan pul - unga ishlangan soatlar xarajati (vazifa yoki loyiha "Maqsad: Mijoz")
            rev = db.q1("""SELECT COALESCE(SUM(amount),0) s FROM transactions WHERE direction='in' AND status!='rejected'
                           AND (client_id=? OR retainer_id IN (SELECT id FROM retainers WHERE client_id=?))""", (c["id"], c["id"]))["s"]
            cost = db.q1("""SELECT COALESCE(SUM(l.cost),0) s, COALESCE(SUM(l.hours),0) h FROM timelogs l JOIN tasks tk ON tk.id=l.task_id
                            WHERE tk.client_id=? OR tk.board_id IN (SELECT id FROM boards WHERE client_id=?)""", (c["id"], c["id"]))
            m = rev - cost["s"]
            pct = f" ({round(m * 100 / rev)}%)" if rev else ""
            spent_h = cost["h"]
            margin = (f'<div class="stats">{ui.stat(t(req, "client.revenue"), money(rev))}'
                      f'{ui.stat(t(req, "client.work_cost"), money(cost["s"]) + " · %g h" % spent_h)}'
                      f'{ui.stat(t(req, "client.margin"), money(m) + pct)}</div>')
        side = (f'<div class="stats">{ui.stat(t(req, "client.mrr"), money(mrr))}'
                f'{ui.stat(t(req, "client.services"), esc(", ".join(services) or "—"))}</div>' + margin
                + ui.card(t(req, "client.deals"), ui.table([t(req, "deal.title"), t(req, "deal.stage"), t(req, "deal.value")],
                          [[f'<a href="{esc(link(req, "/sales/deals/%d" % d["id"]))}">{esc(d["title"])}</a>', _badge(req, "deal.st.", d["stage"]),
                            money(d["value"])] for d in deals]) or ui.empty(req),
                          f'<a class="btn sm" href="{esc(link(req, "/sales/deals/new?" + qs(client=c["id"])))}">+ {esc(t(req, "deal.new"))}</a>'
                          if not P.is_admin(u) else "")
                + ui.card(t(req, "nav.retainers"), ui.table([t(req, "ret.fee"), t(req, "ret.start"), t(req, "common.status")],
                          [[money(r["monthly_fee"]), esc(r["start_date"]), _badge(req, "ret.st.", r["status"])] for r in rets]) or ui.empty(req))
                + (ui.card(t(req, "client.payments"), ui.table([t(req, "tx.date"), t(req, "tx.amount"), t(req, "tx.note")],
                           [[esc(p["tx_date"]), money(p["amount"]), esc(p["note"])] for p in pays]) or ui.empty(req)) if P.can_view_money(u) else ""))
    return ui.layout(req, c["name"] or t(req, "client.new"), _tabs(req, "/sales/clients") + form + side)


# =====================================================================
#  PAKETLAR VA NARXLAR (faqat Asoschi o'zgartiradi)
# =====================================================================
@route("/sales/packages", methods=("GET", "POST"))
def packages(req):
    u = req.user
    require(P.can_view_sales(u))
    can_edit = P.can_edit_prices(u)
    err = ""
    if req.method == "POST":
        require(can_edit)
        pid = req.fi("id")
        data = {"name": req.f("name")[:120], "offer": req.f("offer"), "price": max(0.0, req.ff("price", 0)),
                "is_active": 1 if req.form.get("is_active") else 0}
        if not data["name"] or data["offer"] not in OFFERS:
            err = t(req, "err.invalid")
        else:
            if pid:
                before = db.q1("SELECT * FROM packages WHERE id=?", (pid,))
                if not before:
                    raise HTTPError(404)
                db.ex("UPDATE packages SET name=?, offer=?, price=?, is_active=? WHERE id=?", (*data.values(), pid))
                db.audit(u["id"], "Package", pid, before, data)
            else:
                pid = db.ex("INSERT INTO packages(name, offer, price, is_active, created_at) VALUES (?,?,?,?,?)", (*data.values(), db.now()))
                db.audit(u["id"], "Package", pid, None, data)
            raise Redirect(link(req, "/sales/packages?ok=common.saved"))
    rows = db.q("SELECT * FROM packages ORDER BY is_active DESC, offer, price")
    offers = lambda sel: ui.opt_list([(o, t(req, "offer." + o)) for o in OFFERS], sel)  # noqa: E731
    if can_edit:
        trs = "".join(
            f'<form method="post" class="pkrow">{ui.csrf_input(req)}<input type="hidden" name="id" value="{p["id"]}">'
            f'<input name="name" value="{esc(p["name"])}" maxlength="120" aria-label="{esc(t(req, "pkg.name"))}">'
            f'<select name="offer">{offers(p["offer"])}</select>'
            f'<input name="price" type="number" min="0" step="10000" value="{int(p["price"])}" aria-label="{esc(t(req, "pkg.price"))}">'
            f'<label class="chk"><input type="checkbox" name="is_active" value="1" {"checked" if p["is_active"] else ""}> {esc(t(req, "common.active"))}</label>'
            f'<button class="btn sm ghost">{esc(t(req, "common.save"))}</button></form>' for p in rows)
        new = (f'<form method="post" class="pkrow new">{ui.csrf_input(req)}'
               f'<input name="name" required maxlength="120" placeholder="{esc(t(req, "pkg.name"))}">'
               f'<select name="offer">{offers("website")}</select>'
               f'<input name="price" type="number" min="0" step="10000" placeholder="{esc(t(req, "pkg.price"))}">'
               f'<input type="hidden" name="is_active" value="1"><button class="btn sm">+ {esc(t(req, "pkg.add"))}</button></form>')
        body = ui.card(t(req, "sales.tab.packages"), trs + new)
    else:
        body = ui.card(t(req, "sales.tab.packages"), ui.table([t(req, "pkg.name"), t(req, "deal.offer"), t(req, "pkg.price")],
                       [[esc(p["name"]), esc(t(req, "offer." + p["offer"])), money(p["price"])] for p in rows if p["is_active"]]) or ui.empty(req))
    note = f'<p class="muted">{esc(t(req, "pkg.only_founder"))} {esc(_limits_text(req))}</p>'
    return ui.layout(req, t(req, "sales.tab.packages"), _tabs(req, "/sales/packages") + (f'<div class="flash err">{esc(err)}</div>' if err else "")
                     + note + body)


# =====================================================================
#  RETAINERLAR
# =====================================================================
@route("/retainers")
def retainers(req):
    u = req.user
    require(P.can_view_retainers(u))
    month = M.month_of()
    rows = db.q("""SELECT r.*, c.name cname FROM retainers r JOIN clients c ON c.id=r.client_id
                   ORDER BY CASE r.status WHEN 'active' THEN 0 WHEN 'paused' THEN 1 ELSE 2 END, r.monthly_fee DESC""")
    active = [r for r in rows if r["status"] == "active"]
    churn = M.churn_pct(month)
    ct = M.setting_f("churn_target_pct", 3)
    stats = (f'<div class="stat big"><small>{esc(t(req, "ret.active_n"))}</small><b>{len(active)}</b></div>'
             + ui.stat(t(req, "ret.mrr"), money(M.mrr()))
             + f'<div class="stat {"good" if churn < ct else "bad"}"><small>{esc(t(req, "ret.churn"))}</small><b>{churn:g}%</b>'
               f'<span>{esc(t(req, "ret.churn_target", n=f"{ct:g}"))}</span></div>')
    inv = {i["retainer_id"]: i for i in db.q("SELECT * FROM invoices WHERE month=?", (month,))}
    can_edit = P.can_edit_retainers(u)
    trs = []
    for r in rows:
        i = inv.get(r["id"])
        inv_cell = "—"
        if i:
            inv_cell = _badge(req, "inv.st.", i["status"])
            if i["status"] == "issued" and P.can_add_transaction(u):
                inv_cell += (f' <form method="post" action="{esc(link(req, "/retainers/invoices/%d/paid" % i["id"]))}" class="inl">'
                             f'{ui.csrf_input(req)}<button class="btn sm ghost">{esc(t(req, "inv.mark_paid"))}</button></form>')
        edit = f'<a class="btn sm ghost" href="{esc(link(req, "/retainers/%d/edit" % r["id"]))}">{esc(t(req, "common.edit"))}</a>' if can_edit else ""
        trs.append([f'<a href="{esc(link(req, "/sales/clients/%d" % r["client_id"]))}">{esc(r["cname"])}</a>', money(r["monthly_fee"]),
                    esc(r["start_date"]), _badge(req, "ret.st.", r["status"]), f'{r["profit_share_pct"]:g}%', inv_cell, edit])
    tbl = ui.table([t(req, "client.name"), t(req, "ret.fee"), t(req, "ret.start"), t(req, "common.status"), t(req, "ret.share"),
                    t(req, "inv.this_month"), ""], trs)
    act = ""
    if can_edit:
        act = (f'<form method="post" action="{esc(link(req, "/retainers/invoices"))}" class="inl">{ui.csrf_input(req)}'
               f'<button class="btn ghost">{esc(t(req, "inv.issue", m=month))}</button></form> '
               f'<a class="btn" href="{esc(link(req, "/retainers/new"))}">+ {esc(t(req, "ret.new"))}</a>')
    return ui.layout(req, t(req, "nav.retainers"), _tabs(req, "/retainers") + f'<div class="stats">{stats}</div>'
                     + f'<p class="muted">{esc(t(req, "ret.model_note"))}</p>' + (tbl or ui.empty(req)), act)


@route("/retainers/new", methods=("GET", "POST"))
@route(r"/retainers/(?P<rid>\d+)/edit", methods=("GET", "POST"))
def retainer_edit(req, rid=None):
    u = req.user
    require(P.can_edit_retainers(u))
    r = db.row_dict(db.q1("SELECT * FROM retainers WHERE id=?", (int(rid),))) if rid else None
    if rid and not r:
        raise HTTPError(404)
    err = ""
    deal = db.q1("SELECT * FROM deals WHERE id=?", (req.fi("deal") or 0,))
    if req.method == "POST":
        data = {"client_id": req.fi("client"), "monthly_fee": max(0.0, req.ff("fee", 0)), "start_date": req.f("start"),
                "status": req.f("status") or "active", "stop_date": req.f("stop") or None,
                "profit_share_pct": min(100.0, max(0.0, req.ff("share", 0))), "owner_id": req.fi("owner") or u["id"],
                "notes": req.f("notes")[:1000], "deal_id": deal["id"] if deal else (r["deal_id"] if r else None)}
        if data["status"] == "stopped" and not data["stop_date"]:
            data["stop_date"] = db.today()
        if data["status"] != "stopped":
            data["stop_date"] = None
        if not db.q1("SELECT 1 FROM clients WHERE id=?", (data["client_id"] or 0,)) or data["status"] not in RET_ST or not data["monthly_fee"]:
            err = t(req, "err.invalid")
        elif not valid_date(data["start_date"]) or (data["stop_date"] and (not valid_date(data["stop_date"]) or data["stop_date"] < data["start_date"])):
            err = t(req, "err.date")
        else:
            if r:
                db.ex("""UPDATE retainers SET client_id=?, monthly_fee=?, start_date=?, status=?, stop_date=?, profit_share_pct=?, owner_id=?,
                         notes=?, deal_id=? WHERE id=?""", (*data.values(), r["id"]))
                db.audit(u["id"], "Retainer", r["id"], r, data)
            else:
                rid = db.ex("""INSERT INTO retainers(client_id, monthly_fee, start_date, status, stop_date, profit_share_pct, owner_id, notes,
                               deal_id, created_at) VALUES (?,?,?,?,?,?,?,?,?,?)""", (*data.values(), db.now()))
                db.audit(u["id"], "Retainer", rid, None, data)
            raise Redirect(link(req, "/retainers?ok=common.saved"))
        r = {**(r or {}), **data}
    r = r or {"client_id": deal["client_id"] if deal else None, "monthly_fee": deal["value"] if deal else 0, "start_date": db.today(),
              "status": "active", "stop_date": "", "profit_share_pct": 0, "owner_id": deal["owner_id"] if deal else u["id"], "notes": ""}
    clients_ = db.q("SELECT id, name FROM clients ORDER BY name")
    hid = f'<input type="hidden" name="deal" value="{deal["id"]}">' if deal else ""
    form = f"""<form method="post" class="card form">{ui.csrf_input(req)}{hid}
{f'<div class="flash err">{esc(err)}</div>' if err else ''}
<div class="g2">
{ui.field(t(req, "client.name") + " *", f'<select name="client" required>{ui.options(clients_, r["client_id"], empty="—")}</select>')}
{ui.field(t(req, "ret.fee") + " *", f'<input name="fee" type="number" min="0" step="10000" required value="{int(r["monthly_fee"] or 0)}">')}
{ui.field(t(req, "ret.start"), f'<input name="start" type="date" required value="{esc(r["start_date"] or "")}">')}
{ui.field(t(req, "common.status"), f'<select name="status">{ui.opt_list([(s, t(req, "ret.st." + s)) for s in RET_ST], r["status"])}</select>')}
{ui.field(t(req, "ret.stop"), f'<input name="stop" type="date" value="{esc(r["stop_date"] or "")}">', t(req, "ret.stop_hint"))}
{ui.field(t(req, "ret.share"), f'<input name="share" type="number" min="0" max="100" step="0.5" value="{r["profit_share_pct"]:g}">', t(req, "ret.share_hint"))}
{ui.field(t(req, "sales.owner"), f'<select name="owner">{_users_opts(r["owner_id"])}</select>')}
</div>
{ui.field(t(req, "client.notes"), f'<textarea name="notes" rows="2">{esc(r["notes"])}</textarea>')}
<div class="form-actions"><button class="btn">{esc(t(req, "common.save"))}</button></div></form>"""
    return ui.layout(req, t(req, "ret.edit") if rid else t(req, "ret.new"), _tabs(req, "/retainers") + form)


@route("/retainers/invoices", methods=("POST",))
def issue_invoices(req):
    """Hisob-faktura har oy oldindan chiqariladi: faol retainerlar uchun shu oy hisob-fakturalari."""
    u = req.user
    require(P.can_edit_retainers(u))
    month = M.month_of()
    n = 0
    for r in db.q("SELECT * FROM retainers WHERE status='active' AND start_date <= ?", (month + "-31",)):
        cur = db.get().execute("INSERT OR IGNORE INTO invoices(retainer_id, month, amount, created_at) VALUES (?,?,?,?)",
                               (r["id"], month, r["monthly_fee"], db.now()))
        n += cur.rowcount
    db.get().commit()
    db.audit(u["id"], "Invoice", None, None, {"month": month, "issued": n})
    raise Redirect(link(req, "/retainers?" + qs(ok="inv.issued")))


@route(r"/retainers/invoices/(?P<iid>\d+)/paid", methods=("POST",))
def invoice_paid(req, iid):
    u = req.user
    require(P.can_add_transaction(u))
    i = db.q1("SELECT * FROM invoices WHERE id=?", (int(iid),))
    if not i:
        raise HTTPError(404)
    if i["status"] != "paid":
        r = db.q1("SELECT r.*, c.name cname FROM retainers r JOIN clients c ON c.id=r.client_id WHERE r.id=?", (i["retainer_id"],))
        unit = db.q1("SELECT id FROM departments WHERE code='sales'")
        tid = db.ex("""INSERT INTO transactions(direction, amount, unit_id, category, method, tx_date, note, status, client_id, retainer_id,
                       created_by, created_at) VALUES ('in',?,?,?,?,?,?,'posted',?,?,?,?)""",
                    (i["amount"], unit["id"] if unit else None, "retainer", "bank", db.today(), f'{r["cname"]}: retainer {i["month"]}',
                     r["client_id"], r["id"], u["id"], db.now()))
        db.ex("UPDATE invoices SET status='paid', transaction_id=? WHERE id=?", (tid, i["id"]))
        db.audit(u["id"], "Invoice", i["id"], {"status": "issued"}, {"status": "paid", "transaction_id": tid})
    raise Redirect(link(req, "/retainers?ok=common.saved"))

