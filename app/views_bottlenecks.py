"""Bottleneck sikli: hozir kompaniyani nima to'xtatib turibdi, kim egasi, unga qancha ish va soat ketdi.

Ko'rish: tashkiliy tuzilmani ko'ra oladigan har kim (rank I-IV, admin). Yaratish/tahrirlash/hal qilish: rank I (Asoschi, COO).
Har bir vazifa va loyiha "Maqsad" orqali bottleneckka bog'lanishi mumkin (app/goals.py).
"""
from datetime import datetime

from . import db, ui
from . import perms_v2 as P
from .i18n import t
from . import perms
from .perms import require
from .web import HTTPError, Redirect, esc, link, money, route

STATUSES = ("open", "resolved")


def _stats(bid):
    """Bog'langan vazifalar (to'g'ridan-to'g'ri yoki loyiha orqali), ochiq vazifalar, soat va xarajat."""
    ids = [r["id"] for r in db.q("""SELECT id FROM tasks WHERE archived_at IS NULL AND (bottleneck_id=?
                                    OR board_id IN (SELECT id FROM boards WHERE bottleneck_id=?))""", (bid, bid))]
    if not ids:
        return 0, 0, 0.0, 0.0
    q = ",".join("?" * len(ids))
    open_n = db.q1(f"SELECT COUNT(*) n FROM tasks WHERE id IN ({q}) AND status!='done'", ids)["n"]
    h = db.q1(f"SELECT COALESCE(SUM(hours),0) h, COALESCE(SUM(cost),0) c FROM timelogs WHERE task_id IN ({q})", ids)
    return len(ids), open_n, float(h["h"]), float(h["c"])


def _days(since):
    try:
        return max(0, (datetime.fromisoformat(db.now()[:19]) - datetime.fromisoformat(since[:19])).days)
    except ValueError:
        return 0


@route("/bottlenecks")
def bottlenecks(req):
    u = req.user
    require(P.can_view_org(u))
    edit = P.can_edit_org(u)
    from . import perms
    see_cost = perms.can_see_costs(u)
    rows = db.q("""SELECT b.*, o.full_name oname FROM bottlenecks b LEFT JOIN users o ON o.id=b.owner_id
                   ORDER BY b.status='resolved', b.started_at DESC""")
    cards = []
    for b in rows:
        n, open_n, hours, cost = _stats(b["id"])
        resolved = b["status"] == "resolved"
        days = _days(b["started_at"]) if not resolved else _days(b["started_at"]) - _days(b["resolved_at"] or db.now())
        acts = ""
        if edit:
            acts = f'<a class="btn ghost sm" href="{esc(link(req, "/bottlenecks/%d/edit" % b["id"]))}">{esc(t(req, "common.edit"))}</a>'
            if not resolved:
                acts += (f'<details class="flowd"><summary>{esc(t(req, "bn.resolve"))}</summary>'
                         f'<form method="post" action="{esc(link(req, "/bottlenecks/%d/status" % b["id"]))}" class="flowf">{ui.csrf_input(req)}'
                         f'<textarea name="resolution" rows="2" required minlength="5" placeholder="{esc(t(req, "bn.resolution_ph"))}"></textarea>'
                         f'<button class="btn sm" name="status" value="resolved">✔ {esc(t(req, "bn.resolve"))}</button></form></details>')
            else:
                acts += (f'<form method="post" action="{esc(link(req, "/bottlenecks/%d/status" % b["id"]))}">{ui.csrf_input(req)}'
                         f'<button class="btn ghost sm" name="status" value="open">{esc(t(req, "bn.reopen"))}</button></form>')
            if perms.is_ceo(u):
                acts += (f'<form method="post" action="{esc(link(req, "/bottlenecks/%d/delete" % b["id"]))}" data-confirm="{esc(t(req, "bn.delete_confirm"))}">'
                         f'{ui.csrf_input(req)}<button class="btn ghost danger sm">🗑 {esc(t(req, "bn.delete"))}</button></form>')
        badge = (f'<span class="badge ok">{esc(t(req, "bn.st.resolved"))}</span>' if resolved
                 else f'<span class="badge bad">{esc(t(req, "bn.st.open"))}</span>')
        res = f'<p class="bn-res"><b>{esc(t(req, "bn.resolution"))}:</b> {esc(b["resolution"])}</p>' if resolved and b["resolution"] else ""
        cards.append(
            f'<article class="card bn{" done" if resolved else ""}" id="bn{b["id"]}"><div class="bn-top"><h3>⚑ {esc(b["title"])}</h3>{badge}</div>'
            f'<p>{esc(b["description"]) or "—"}</p>{res}'
            f'<div class="bn-stats"><span><small>{esc(t(req, "bn.owner"))}</small><b>{esc(b["oname"] or "—")}</b></span>'
            f'<span><small>{esc(t(req, "bn.started"))}</small><b>{esc(b["started_at"][:10])}</b></span>'
            f'<span><small>{esc(t(req, "bn.days"))}</small><b>{days}</b></span>'
            f'<span><small>{esc(t(req, "bn.tasks"))}</small><b>{n} <em class="muted">({open_n} {esc(t(req, "bn.open_tasks"))})</em></b></span>'
            f'<span><small>{esc(t(req, "bn.hours"))}</small><b>{hours:g}</b></span>'
            + (f'<span><small>{esc(t(req, "bn.cost"))}</small><b>{esc(money(cost))}</b></span>' if see_cost else "") + '</div>'
            f'<div class="bn-acts">{acts}<a class="btn ghost sm" href="{esc(link(req, "/tasks/all?bn=%d" % b["id"]))}">{esc(t(req, "bn.see_tasks"))}</a></div></article>')
    body = "".join(cards) or ui.card("", f'<p class="muted">{esc(t(req, "bn.empty"))}</p>')
    act = f'<a class="btn" href="{esc(link(req, "/bottlenecks/new"))}">+ {esc(t(req, "bn.new"))}</a>' if edit else ""
    return ui.layout(req, t(req, "nav.bottlenecks"), f'<p class="sub">{esc(t(req, "bn.lead"))}</p>' + body, act)


@route("/bottlenecks/new", methods=("GET", "POST"))
@route(r"/bottlenecks/(?P<bid>\d+)/edit", methods=("GET", "POST"))
def bottleneck_edit(req, bid=None):
    u = req.user
    require(P.can_edit_org(u))
    b = db.q1("SELECT * FROM bottlenecks WHERE id=?", (int(bid),)) if bid else None
    if bid and not b:
        raise HTTPError(404)
    vals = dict(b) if b else {"title": "", "description": "", "owner_id": None}
    err = ""
    if req.method == "POST":
        vals = {"title": " ".join(req.f("title").split())[:160], "description": req.f("description")[:2000], "owner_id": req.fi("owner")}
        if not vals["title"]:
            err = t(req, "err.invalid")
        elif vals["owner_id"] and not db.q1("SELECT 1 FROM users WHERE id=? AND is_active=1", (vals["owner_id"],)):
            err = t(req, "err.invalid")
        else:
            now = db.now()
            if b:
                db.ex("UPDATE bottlenecks SET title=?, description=?, owner_id=? WHERE id=?", (*vals.values(), b["id"]))
                db.audit(u["id"], "Bottleneck", b["id"], dict(b), vals)
            else:
                new_id = db.ex("""INSERT INTO bottlenecks(title, description, owner_id, status, started_at, created_by, created_at)
                                  VALUES (?,?,?,'open',?,?,?)""", (*vals.values(), now, u["id"], now))
                db.audit(u["id"], "Bottleneck", new_id, None, vals)
                if vals["owner_id"] and vals["owner_id"] != u["id"]:
                    from .views_work import _lang
                    db.notify(vals["owner_id"], t(_lang(vals["owner_id"]), "notif.bn_owner", title=vals["title"]), "/bottlenecks")
            raise Redirect(link(req, "/bottlenecks?ok=common.saved"))
    people = db.q("SELECT id, full_name name FROM users WHERE is_active=1 ORDER BY full_name")
    form = f"""<form method="post" class="card form">{ui.csrf_input(req)}
{f'<div class="flash err">{esc(err)}</div>' if err else ''}
{ui.field(t(req, "bn.title") + " *", f'<input name="title" required maxlength="160" value="{esc(vals["title"])}" placeholder="{esc(t(req, "bn.title_ph"))}">')}
{ui.field(t(req, "common.description"), f'<textarea name="description" rows="4" placeholder="{esc(t(req, "bn.desc_ph"))}">{esc(vals["description"])}</textarea>')}
{ui.field(t(req, "bn.owner"), f'<select name="owner">{ui.options(people, vals["owner_id"], empty="—")}</select>')}
<div class="evfoot"><a class="btn ghost" href="{esc(link(req, "/bottlenecks"))}">{esc(t(req, "common.cancel"))}</a><button class="btn">{esc(t(req, "common.save"))}</button></div>
</form>"""
    return ui.layout(req, t(req, "bn.edit") if b else t(req, "bn.new"), form)


@route(r"/bottlenecks/(?P<bid>\d+)/status", methods=("POST",))
def bottleneck_status(req, bid):
    u = req.user
    require(P.can_edit_org(u))
    b = db.q1("SELECT * FROM bottlenecks WHERE id=?", (int(bid),))
    if not b:
        raise HTTPError(404)
    st = req.f("status")
    if st not in STATUSES:
        raise HTTPError(400)
    if st == "resolved":
        res = req.f("resolution").strip()[:2000]
        if len(res) < 5:
            raise Redirect(link(req, "/bottlenecks?err=bn.err_resolution"))
        db.ex("UPDATE bottlenecks SET status='resolved', resolved_at=?, resolution=? WHERE id=?", (db.now(), res, b["id"]))
    else:
        db.ex("UPDATE bottlenecks SET status='open', resolved_at=NULL WHERE id=?", (b["id"],))
    db.audit(u["id"], "Bottleneck", b["id"], {"status": b["status"]}, {"status": st})
    raise Redirect(link(req, "/bottlenecks?ok=common.saved"))


@route(r"/bottlenecks/(?P<bid>\d+)/delete", methods=("POST",))
def bottleneck_delete(req, bid):
    """Bottleneckni o'chirish (Founder/CEO). Bog'langan vazifa va loyihalar qoladi, faqat "Maqsad" bog'lanishi uziladi."""
    u = req.user
    require(perms.is_ceo(u))
    b = db.q1("SELECT * FROM bottlenecks WHERE id=?", (int(bid),))
    if not b:
        raise HTTPError(404)
    db.ex("UPDATE tasks SET bottleneck_id=NULL WHERE bottleneck_id=?", (b["id"],))
    db.ex("UPDATE boards SET bottleneck_id=NULL WHERE bottleneck_id=?", (b["id"],))
    db.ex("DELETE FROM bottlenecks WHERE id=?", (b["id"],))
    db.audit(u["id"], "Bottleneck", b["id"], dict(b), None)
    raise Redirect(link(req, "/bottlenecks?ok=bn.deleted"))
