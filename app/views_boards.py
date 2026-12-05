"""Vazifa doskalari (prototipdagi "Project"): loyihalar ro'yxati -> doska -> ustunlar -> kartalar (tasks).

Ustun turi kartaning holatini belgilaydi (tasks.status), shuning uchun bosh sahifa, hisobotlar va
bo'limlararo arizalar avvalgidek ishlaydi. Karta sudrab (drag & drop) yoki menyudagi "Ko'chirish" orqali o'tkaziladi;
JavaScript o'chiq bo'lsa ham hammasi oddiy formalar bilan ishlaydi.

Kim nima qiladi:
  doskani ko'radi       - doska bo'limlari a'zolari, muallif, rahbariyat, admin
  doska yaratadi        - admin, rahbariyat, bo'lim boshlig'i (o'z bo'limlari uchun)
  ustunlarni boshqaradi - admin, muallif, doska bo'limlaridan birining boshlig'i
  karta qo'shadi        - doska bo'limlari a'zolari
  kartani ko'chiradi    - vazifani tahrirlay oladigan yoki ijrochisi (perms.can_change_task_status)
"""
from . import db, files, goals, perms, taskflow, ui
from .i18n import t
from .perms import require
from .views_files import upload_fields
from .web import HTTPError, Redirect, Response, esc, link, money, route, safe_int, valid_date
from .views_work import _lang, sync_request_done, task_tabs

COL_TYPES = ("assigned", "acknowledged", "in_progress", "completed", "in_review", "return_fixes", "dropped", "approved")
# Ustun turi -> vazifa holati (tasks.status)
TYPE_STATUS = {"assigned": "todo", "acknowledged": "todo", "in_progress": "in_progress", "return_fixes": "in_progress",
               "completed": "review", "in_review": "review", "approved": "done", "dropped": "done"}
TYPE_COLOR = {"assigned": "#3a7bff", "acknowledged": "#22a45d", "in_progress": "#d4a72c", "completed": "#a855f7",
              "in_review": "#f08c3c", "return_fixes": "#a4683a", "dropped": "#e5484d", "approved": "#16a34a"}
# Ustun turlari ikonkalari (bir xil uslubdagi chiziqli SVG, rangi ustun rangidan olinadi)
TYPE_ICON = {
    "assigned": '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M22 12h-6l-2 3h-4l-2-3H2"/><path d="M5.45 5.11 2 12v6a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2v-6l-3.45-6.89A2 2 0 0 0 16.76 4H7.24a2 2 0 0 0-1.79 1.11z"/></svg>',
    "acknowledged": '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/></svg>',
    "in_progress": '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="10"/><path d="M12 6v6l4 2"/></svg>',
    "completed": '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="10"/><path d="m8 12 3 3 5-6"/></svg>',
    "in_review": '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="m21 21-4.3-4.3"/></svg>',
    "return_fixes": '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 12a9 9 0 1 0 3-6.7L3 8"/><path d="M3 3v5h5"/></svg>',
    "dropped": '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="10"/><path d="m15 9-6 6M9 9l6 6"/></svg>',
    "approved": '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 2 15 5h4v4l3 3-3 3v4h-4l-3 3-3-3H5v-4l-3-3 3-3V5h4z"/><path d="m8.5 12 2.5 2.5 4.5-5"/></svg>',
}
DONE_TYPES = ("completed", "approved")
SYNC_TYPES = ("completed", "in_review", "approved")  # arizaga "bajarildi" deb yoziladi
COLORS = ("#0061fe", "#7c3aed", "#e11d48", "#ea580c", "#16a34a", "#0891b2", "#86754a", "#585858")


# =====================================================================
#  YORDAMCHILAR
# =====================================================================
def create_board(name, description, deadline, color, creator_id, dept_ids, lang="uz"):
    """Doska + standart 8 ta ustun. Seed ham shundan foydalanadi."""
    now = db.now()
    bid = db.ex("INSERT INTO boards(name, description, deadline, color, creator_id, created_at, updated_at) VALUES (?,?,?,?,?,?,?)",
                (name, description, deadline or None, color, creator_id, now, now))
    for d in sorted(dept_ids):
        db.ex("INSERT INTO board_departments(board_id, department_id) VALUES (?,?)", (bid, d))
    for i, typ in enumerate(COL_TYPES):
        db.ex("INSERT INTO board_columns(board_id, title, type, position, created_at) VALUES (?,?,?,?,?)",
              (bid, t(lang, "col." + typ), typ, i, now))
    return bid


def board_health(b):
    """Loyiha salomatligi: late / at_risk / on_track (muddati o'tgan vazifalar va byudjetdan), sarflangan soat, xarajat."""
    today = db.today()
    ids = [r["id"] for r in db.q("SELECT id FROM tasks WHERE board_id=? AND archived_at IS NULL", (b["id"],))]
    spent = cost = 0.0
    if ids:
        q = ",".join("?" * len(ids))
        r = db.q1(f"SELECT COALESCE(SUM(hours),0) h, COALESCE(SUM(cost),0) c FROM timelogs WHERE task_id IN ({q})", ids)
        spent, cost = float(r["h"]), float(r["c"])
    overdue = db.q1("""SELECT COUNT(*) n FROM tasks WHERE board_id=? AND archived_at IS NULL AND status!='done'
                       AND due_date IS NOT NULL AND due_date!='' AND due_date < ?""", (b["id"], today))["n"]
    open_n = db.q1("SELECT COUNT(*) n FROM tasks WHERE board_id=? AND archived_at IS NULL AND status!='done'", (b["id"],))["n"]
    budget = b["hours_budget"] or 0
    if (b["deadline"] and b["deadline"] < today and open_n) or overdue >= 3:
        return "late", spent, cost
    if overdue or (budget and spent > budget):
        return "at_risk", spent, cost
    return "on_track", spent, cost


def _board_delete_ui(req, b):
    u = req.user
    if not perms.can_delete_board(u, b):
        return ""
    fresh = b["creator_id"] == u["id"] and perms._age_min(b["created_at"]) <= perms.DELETE_WINDOW_MIN
    action = esc(link(req, "/boards/%d/delete" % b["id"]))
    if fresh:
        return (f'<form method="post" action="{action}" data-confirm="{esc(t(req, "board.confirm_delete"))}">{ui.csrf_input(req)}'
                f'<button class="danger">{esc(t(req, "common.delete"))}</button></form>')
    return (f'<details class="ksub"><summary class="danger">{esc(t(req, "common.delete"))}</summary>'
            f'<form method="post" action="{action}" class="kdel">{ui.csrf_input(req)}'
            f'<input name="reason" required minlength="5" maxlength="300" placeholder="{esc(t(req, "flow.delete_reason"))}">'
            f'<button class="danger">{esc(t(req, "common.delete"))}</button></form></details>')


def _board(bid):
    b = db.q1("SELECT * FROM boards WHERE id=?", (bid,))
    if not b:
        raise HTTPError(404)
    return b


def _column(cid):
    c = db.q1("SELECT * FROM board_columns WHERE id=?", (cid,))
    if not c:
        raise HTTPError(404)
    return c


def _columns(bid):
    return db.q("SELECT * FROM board_columns WHERE board_id=? ORDER BY position, id", (bid,))


def _progress(bid):
    """Bajarilgan kartalar ulushi (to'xtatilganlar hisobga olinmaydi)."""
    r = db.q1("""SELECT SUM(CASE WHEN c.type IN ('completed','approved') THEN 1 ELSE 0 END) done,
                        SUM(CASE WHEN c.type='dropped' THEN 0 ELSE 1 END) total
                 FROM tasks t JOIN board_columns c ON c.id=t.column_id WHERE t.board_id=? AND t.archived_at IS NULL""", (bid,))
    total = r["total"] or 0
    return round(100 * (r["done"] or 0) / total) if total else 0


def _renumber(ids):
    conn = db.get()
    conn.executemany("UPDATE tasks SET position=? WHERE id=?", [(i, x) for i, x in enumerate(ids)])
    conn.commit()


def _back(req, b):
    return link(req, f"/boards/{b['id']}")


def _menu(req, label, inner, cls=""):
    """⋮ menyu (details/summary - JavaScript kerak emas)."""
    return (f'<details class="kmenu {cls}"><summary aria-label="{esc(label)}" title="{esc(label)}">⋮</summary>'
            f'<div class="kmenu-pop">{inner}</div></details>')


# =====================================================================
#  LOYIHALAR RO'YXATI
# =====================================================================
@route("/tasks")
def boards_list(req):
    u = req.user
    dept = safe_int(req.query.get("dept")) or (req.dept_ctx["id"] if req.dept_ctx else None)
    dmap = {}
    for r in db.q("SELECT * FROM board_departments"):
        dmap.setdefault(r["board_id"], set()).add(r["department_id"])
    depts = {d["id"]: d for d in db.q("SELECT * FROM departments")}
    counts = {r["board_id"]: r["n"] for r in db.q("SELECT board_id, COUNT(*) n FROM tasks WHERE board_id IS NOT NULL AND archived_at IS NULL GROUP BY board_id")}
    all_boards = db.q("SELECT * FROM boards ORDER BY created_at DESC, id DESC")
    covers = files.counts("board", [b["id"] for b in all_boards])
    cards = []
    for b in all_boards:
        bd = dmap.get(b["id"], set())
        if not perms.can_view_board(u, b, bd) or (dept and dept not in bd):
            continue
        pct = _progress(b["id"])
        chips = " ".join(ui.dept_chip(depts[i]) for i in sorted(bd, key=lambda i: depts[i]["name"]) if i in depts)
        menu = ""
        if perms.can_manage_board(u, b, bd):
            menu = _menu(req, t(req, "board.menu"),
                         f'<a href="{esc(link(req, "/boards/%d/edit" % b["id"]))}">{esc(t(req, "common.edit"))}</a>'
                         + _board_delete_ui(req, b))
        href = esc(link(req, "/boards/%d" % b["id"]))
        initial = esc(b["name"][:1].upper())
        deadline = esc(b["deadline"]) if b["deadline"] else esc(t(req, "board.no_deadline"))
        tok = covers.get(b["id"], (None, 0))[0]
        cover = f'<img src="/files/{esc(tok)}" alt="" loading="lazy">' if tok else f"<span>{initial}</span>"
        cards.append(f"""<article class="pcard" style="--c:{esc(b["color"])}">
<a class="pcover{" has-img" if tok else ""}" href="{href}" aria-label="{esc(b["name"])}">{cover}</a>
<div class="pbar" title="{esc(t(req, "board.progress"))}: {pct}%"><small>{pct}%</small><i><b style="width:{pct}%"></b></i></div>
<div class="ptitle"><span class="pav">{initial}</span><a href="{href}">{esc(b["name"])}</a>{menu}</div>
<div class="pmeta"><span>{esc(b["created_at"][:10])}</span><span title="{esc(t(req, "board.deadline"))}">{deadline}</span></div>
<div class="pchips">{chips}<small class="muted">{esc(t(req, "board.cards", n=counts.get(b["id"], 0)))}</small></div>
</article>""")
    vis = [d for d in depts.values() if d["id"] in perms.visible_department_ids(u)]
    dhid = f'<input type="hidden" name="d" value="{esc(req.query["d"])}">' if req.query.get("d") else ""
    filt = (f'<form class="filters" method="get">{dhid}<select name="dept" data-autosubmit aria-label="{esc(t(req, "common.department"))}">'
            f'{ui.options(sorted(vis, key=lambda d: d["name"]), dept, empty=t(req, "common.all_departments"))}</select></form>')
    act = ""
    if perms.can_create_board(u):
        act = f'<a class="btn" href="{esc(link(req, "/boards/new"))}">+ {esc(t(req, "board.new"))}</a>'
    grid = f'<div class="pgrid">{"".join(cards)}</div>' if cards else ui.empty(req, "board.empty")
    return ui.layout(req, t(req, "nav.tasks"), task_tabs(req, "/tasks") + filt + grid, act)


# =====================================================================
#  LOYIHA (DOSKA) YARATISH / TAHRIRLASH / O'CHIRISH
# =====================================================================
def _pick(rows, chosen):
    return ui.pick_grid("dept", rows, chosen)


@route("/boards/new", methods=("GET", "POST"))
@route(r"/boards/(?P<bid>\d+)/edit", methods=("GET", "POST"))
def board_edit(req, bid=None):
    u = req.user
    b = _board(int(bid)) if bid else None
    old = perms.board_dept_ids(b) if b else set()
    require(perms.can_manage_board(u, b, old) if b else perms.can_create_board(u))
    choices = perms.board_dept_choices(u)
    allowed = {d["id"] for d in choices} | old
    rows = ui.form_depts(selected=old, scope=allowed)
    start = old or ({req.dept_ctx["id"]} if req.dept_ctx and req.dept_ctx["id"] in allowed else
                    ({rows[0]["id"]} if len(rows) == 1 else set()))
    vals = dict(b) if b else {"name": "", "description": "", "deadline": "", "color": COLORS[0]}
    vals["depts"] = set(start)
    vals["owner"] = (b["owner_id"] or b["creator_id"]) if b else (u["id"] if perms.is_founder(u) else None)
    vals["goal"] = goals.value_of(b) if b else req.query.get("goal", "")
    vals["hours_budget"] = (b["hours_budget"] if b else 0) or 0
    owner_need = not perms.is_founder(u)          # asoschi yaratsa - egasi o'zi (ixtiyoriy)
    people = db.q("SELECT id, full_name name FROM users WHERE is_active=1 ORDER BY full_name")
    err = ""
    if req.method == "POST":
        nv = {"name": req.f("name"), "description": req.f("description"), "deadline": req.f("deadline") or None,
              "color": req.f("color") if req.f("color") in COLORS else COLORS[0]}
        sel = {safe_int(x) for x in req.form_multi.get("dept", [])} - {None}
        owner = req.fi("owner") or (u["id"] if not owner_need else None)
        gvals, gok = goals.parse(u, req.f("goal"))
        budget = req.ff("hours_budget", 0)
        plan, ferr = files.validate_form(req, allow_files=False)
        if not nv["name"] or len(nv["name"]) > 120 or len(nv["description"]) > 5000:
            err = t(req, "board.err_name")
        elif not owner or not db.q1("SELECT 1 FROM users WHERE id=? AND is_active=1", (owner,)):
            err = t(req, "board.err_owner")
        elif not gok:
            err = t(req, "goal.err_required")
        elif not (0 <= (budget or 0) <= 100000):
            err = t(req, "err.invalid")
        elif ferr:
            err = t(req, ferr)
        elif nv["deadline"] and not valid_date(nv["deadline"]):
            err = t(req, "err.date")
        elif not sel:
            err = t(req, "board.err_depts")
        elif not sel <= allowed:
            err = t(req, "err.403")
        else:
            if b:
                db.ex("UPDATE boards SET name=?, description=?, deadline=?, color=?, updated_at=? WHERE id=?",
                      (*nv.values(), db.now(), b["id"]))
                db.ex("DELETE FROM board_departments WHERE board_id=?", (b["id"],))
                for d in sorted(sel):
                    db.ex("INSERT INTO board_departments(board_id, department_id) VALUES (?,?)", (b["id"], d))
                db.audit(u["id"], "Board", b["id"], {**dict(b), "departments": sorted(old)}, {**nv, "departments": sorted(sel), "owner_id": owner})
                new_id = b["id"]
            else:
                new_id = create_board(nv["name"], nv["description"], nv["deadline"], nv["color"], u["id"], sel, req.lang)
                db.audit(u["id"], "Board", new_id, None, {**nv, "departments": sorted(sel), "owner_id": owner})
            db.ex("UPDATE boards SET owner_id=?, seat_id=?, bottleneck_id=?, client_id=?, venture_id=?, hours_budget=? WHERE id=?",
                  (owner, gvals["seat_id"], gvals["bottleneck_id"], gvals["client_id"], gvals["venture_id"], budget or 0, new_id))
            if owner != u["id"]:
                db.notify(owner, t(_lang(owner), "notif.board_owner", name=u["full_name"], title=nv["name"]), f"/boards/{new_id}")
            if req.form.get("remove_image") == "1":
                for a in files.listing("board", new_id, "image"):
                    files.delete(a["token"])
            files.apply(plan, "board", new_id, u["id"])
            raise Redirect(link(req, f"/boards/{new_id}?ok=common.saved"))
        vals = {**vals, **nv, "depts": sel, "owner": owner, "goal": req.f("goal"), "hours_budget": budget or 0}
    swatches = "".join(
        f'<label class="swatch" style="--c:{c}"><input type="radio" name="color" value="{c}"{" checked" if c == vals["color"] else ""}>'
        f'<span aria-label="{c}"></span></label>' for c in COLORS)
    back = link(req, f"/boards/{b['id']}" if b else "/tasks")
    form = f"""<form method="post" class="card form evform" enctype="multipart/form-data">{ui.csrf_input(req)}
{f'<div class="flash err" role="alert">{esc(err)}</div>' if err else ''}
<div class="evgrid">
<div>
{ui.field(t(req, "board.name"), f'<input name="name" required maxlength="120" value="{esc(vals["name"])}" placeholder="{esc(t(req, "board.name_ph"))}">')}
{ui.field(t(req, "board.owner") + ("" if not owner_need else " *"), f'<select name="owner"{" required" if owner_need else ""}>{ui.options(people, vals["owner"], empty="—")}</select>', t(req, "board.owner_hint"))}
<div class="g2">
{ui.field(t(req, "goal.label") + " *", goals.select(req, u, vals["goal"]), t(req, "goal.hint"))}
{ui.field(t(req, "board.hours_budget"), f'<input type="number" name="hours_budget" min="0" step="1" value="{vals["hours_budget"]:g}">', t(req, "board.hours_budget_hint"))}
</div>
<div class="g2">
{ui.field(t(req, "board.deadline"), f'<input type="date" name="deadline" value="{esc(vals["deadline"] or "")}">')}
<div class="fld"><span>{esc(t(req, "board.color"))}</span><div class="swatches">{swatches}</div></div>
</div>
{upload_fields(req, "board", b["id"] if b else None, allow_files=False)}
{ui.field(t(req, "common.description"), f'<textarea name="description" rows="6" maxlength="5000">{esc(vals["description"] or "")}</textarea>')}
</div>
<div class="aud-box">
<span class="fld-t">{esc(t(req, "board.depts"))}</span>
{_pick(rows, vals["depts"]) if rows else ui.empty(req)}
<em class="muted small">{esc(t(req, "board.depts_hint"))}</em>
</div>
</div>
<div class="evfoot"><a class="btn ghost" href="{esc(back)}">{esc(t(req, "common.cancel"))}</a><button class="btn">{esc(t(req, "common.save"))}</button></div>
</form>"""
    return ui.layout(req, t(req, "board.edit") if b else t(req, "board.new"), form)


@route(r"/boards/(?P<bid>\d+)/delete", methods=("POST",))
def board_delete(req, bid):
    u = req.user
    b = _board(int(bid))
    depts = perms.board_dept_ids(b)
    require(perms.can_manage_board(u, b, depts) and perms.can_delete_board(u, b))
    fresh = b["creator_id"] == u["id"] and perms._age_min(b["created_at"]) <= perms.DELETE_WINDOW_MIN
    reason = req.f("reason")[:300]
    if not fresh and len(reason) < 5:
        raise Redirect(link(req, "/tasks?err=flow.err_delete_reason"))
    # Vazifalar o'chmaydi: "Barcha vazifalar" ro'yxatida qoladi
    db.ex("UPDATE tasks SET board_id=NULL, column_id=NULL WHERE board_id=?", (b["id"],))
    files.delete_for("board", b["id"])
    db.ex("DELETE FROM boards WHERE id=?", (b["id"],))
    db.audit(u["id"], "Board", b["id"], {**dict(b), "departments": sorted(depts)}, {"deleted_reason": reason} if reason else None)
    raise Redirect(link(req, "/tasks?ok=common.deleted"))


def task_actions(req, x, back=""):
    """⋮ menyu: "Arxivga" (vazifa saqlanadi) yoki "O'chirish" (butunlay). Arxivdagi uchun - "Qaytarish" va "Butunlay o'chirish"."""
    bk = f'<input type="hidden" name="back" value="{esc(back)}">' if back else ""
    act = "restore" if x["archived_at"] else "archive"
    label = t(req, "task.restore" if x["archived_at"] else "task.archive")
    delete_label = t(req, "task.delete_forever" if x["archived_at"] else "common.delete")
    out = (f'<form method="post" action="{esc(link(req, "/tasks/%d/archive" % x["id"]))}">{ui.csrf_input(req)}{bk}'
           f'<button name="action" value="{act}">{esc(label)}</button></form>')
    u = req.user
    if perms.can_delete_task(u, x):
        if perms.is_admin(u) and not (x["creator_id"] == u["id"] and perms._age_min(x["created_at"]) <= perms.DELETE_WINDOW_MIN):
            # Admin: faqat sabab bilan
            out += (f'<details class="ksub"><summary class="danger">{esc(delete_label)}</summary>'
                    f'<form method="post" action="{esc(link(req, "/tasks/%d/delete" % x["id"]))}" class="kdel">{ui.csrf_input(req)}{bk}'
                    f'<input name="reason" required minlength="5" maxlength="300" placeholder="{esc(t(req, "flow.delete_reason"))}">'
                    f'<button class="danger">{esc(t(req, "common.delete"))}</button></form></details>')
        else:
            out += (f'<form method="post" action="{esc(link(req, "/tasks/%d/delete" % x["id"]))}" '
                    f'data-confirm="{esc(t(req, "task.confirm_delete"))}">{ui.csrf_input(req)}{bk}'
                    f'<button class="danger">{esc(delete_label)}</button></form>')
    return out


# =====================================================================
#  DOSKA
# =====================================================================
def _card(req, x, cols, can_move, can_edit, att=(None, 0)):
    u = req.user
    meta = []
    if x["due_date"]:
        late = x["due_date"] < db.today() and x["status"] != "done"
        meta.append(f'<span class="bc-due{" late" if late else ""}" title="{esc(t(req, "common.due"))}">🕒 {esc(x["due_date"][5:])}</span>')
    if x["description"]:
        meta.append(f'<span class="bc-desc" title="{esc(t(req, "common.description"))}">≡</span>')
    if x["priority"] in ("high", "urgent"):
        meta.append(ui.prio_badge(req, x["priority"]))
    if att[1]:
        meta.append(f'<span class="bc-att" title="{esc(t(req, "file.files"))}">📎 {att[1]}</span>')
    if x["notify"] != "off":
        meta.append(f'<span title="{esc(t(req, "task.notify"))}">🔔</span>')
    ck = db.q1("SELECT COUNT(*) n, COALESCE(SUM(done),0) d FROM task_checklist WHERE task_id=?", (x["id"],))
    if ck["n"]:
        meta.append(f'<span class="bc-ck{" done" if ck["d"] == ck["n"] else ""}" title="{esc(t(req, "check.title"))}">☑ {ck["d"]}/{ck["n"]}</span>')
    if x["blocked_at"]:
        meta.insert(0, f'<span class="bc-block" title="{esc(x["blocked_reason"])}">⛔ {esc(t(req, "block.short"))}</span>')
    mins, finished = taskflow.duration(x)
    if mins is not None:
        meta.append(f'<span class="bc-dur{" done" if finished else ""}" title="{esc(t(req, "flow.dur_title" if finished else "flow.dur_running"))}">'
                    f'⏱ {esc(taskflow.fmt_duration(req, mins))}</span>')
    if x["aname"]:
        meta.append(f'<span class="bc-av" title="{esc(t(req, "task.assignee"))}: {esc(x["aname"])}">{esc(x["aname"][:1])}</span>')
    items = [f'<a href="{esc(link(req, "/tasks/%d/edit" % x["id"]))}">{esc(t(req, "common.edit"))}</a>'] if can_edit else []
    items.append(f'<a href="{esc(link(req, "/tasks/%d" % x["id"]))}">{esc(t(req, "board.detail"))}</a>')
    if can_move:
        btns = "".join(f'<button name="column" value="{c["id"]}"><i class="mv-dot" style="background:{TYPE_COLOR.get(c["type"], "#888")}"></i>{esc(c["title"])}</button>'
                       for c in cols if c["id"] != x["column_id"] and perms.can_move_task_to(u, x, c["type"]))
        items.append(f'<details class="ksub"><summary>{esc(t(req, "board.move_to"))}</summary>'
                     f'<form method="post" action="{esc(link(req, "/tasks/%d/move" % x["id"]))}">{ui.csrf_input(req)}{btns}</form></details>')
    if can_edit:
        items.append(task_actions(req, x))
    drag = ' draggable="true"' if can_move else ""
    mine = " mine" if x["assignee_id"] == u["id"] else ""
    meta_html = f'<div class="bc-meta">{"".join(meta)}</div>' if meta else ""
    img = f'<img class="bc-img" src="/files/{esc(att[0])}" alt="" loading="lazy">' if att[0] else ""
    return (f'<article class="bcard{mine}" data-task="{x["id"]}"{drag}>{img}<div class="bc-top">'
            f'<a class="bc-t" href="{esc(link(req, "/tasks/%d" % x["id"]))}">{esc(x["title"])}</a>'
            f'{_menu(req, t(req, "board.menu"), "".join(items))}</div>{meta_html}</article>')


def _column_menu(req, c, i, n, count):
    types = ui.opt_list([(k, t(req, "col." + k)) for k in COL_TYPES], c["type"])
    base = "/boards/columns/%d" % c["id"]
    moves = ""
    if i > 0:
        moves += f'<button name="dir" value="left">← {esc(t(req, "board.move_left"))}</button>'
    if i < n - 1:
        moves += f'<button name="dir" value="right">{esc(t(req, "board.move_right"))} →</button>'
    inner = (f'<form method="post" action="{esc(link(req, base + "/edit"))}" class="kmenu-form">{ui.csrf_input(req)}'
             f'<input name="title" required maxlength="60" value="{esc(c["title"])}" aria-label="{esc(t(req, "board.col_title"))}">'
             f'<select name="type" aria-label="{esc(t(req, "board.col_type"))}">{types}</select>'
             f'<button class="btn sm">{esc(t(req, "common.save"))}</button></form>')
    if moves:
        inner += f'<form method="post" action="{esc(link(req, base + "/move"))}">{ui.csrf_input(req)}{moves}</form>'
    if count == 0 and n > 1:
        inner += (f'<form method="post" action="{esc(link(req, base + "/delete"))}" data-confirm="{esc(t(req, "common.confirm_delete"))}">'
                  f'{ui.csrf_input(req)}<button class="danger">{esc(t(req, "common.delete"))}</button></form>')
    else:
        inner += f'<p class="muted small">{esc(t(req, "board.err_col_not_empty"))}</p>'
    return _menu(req, t(req, "board.menu"), inner, "colmenu")


def _board_people(b):
    ids = ",".join(str(int(i)) for i in perms.board_dept_ids(b)) or "0"
    return db.q(f"""SELECT DISTINCT u.id, u.full_name AS name FROM memberships m JOIN users u ON u.id=m.user_id
                    WHERE m.department_id IN ({ids}) AND u.is_active=1 ORDER BY u.full_name""")


def _add_column_dialog(req, b):
    """Prototipdagi "Add Column" oynasi: nom, tur, rasm, tavsif, muddat, eslatma, mas'ul, teglar."""
    types = ui.opt_list([(k, t(req, "col." + k)) for k in COL_TYPES], "assigned")
    people = ui.options(_board_people(b), None, empty=t(req, "board.col_pick_assignee"))
    notify = ui.opt_list([("1", t(req, "board.notify_on")), ("0", t(req, "board.notify_off"))], "1")
    err = req.query.get("err") if req.query.get("add") == "col" else ""
    err_html = f'<div class="flash err">{esc(t(req, err))}</div>' if err else ""
    auto = " data-autoopen" if req.query.get("add") == "col" else ""
    return f"""<dialog class="modal" id="addcol"{auto} aria-labelledby="addcol-h">
<form method="post" action="{esc(link(req, "/boards/%d/columns" % b["id"]))}" enctype="multipart/form-data" class="form">{ui.csrf_input(req)}
<button type="button" class="modal-x" data-close-dialog aria-label="{esc(t(req, "common.cancel"))}">✕</button>
<h2 id="addcol-h">{esc(t(req, "board.add_column"))}</h2>{err_html}
<div class="g3">
{ui.field(t(req, "board.col_title"), f'<input name="title" required maxlength="60" placeholder="{esc(t(req, "board.col_title_ph"))}">')}
{ui.field(t(req, "board.col_type"), f'<select name="type">{types}</select>')}
{ui.field(t(req, "board.col_image"), f'<span class="filepick">{esc(t(req, "board.change_image"))} 📎<input type="file" name="image" accept="{files.ACCEPT_IMAGE}"></span>')}
</div>
{ui.field(t(req, "common.description"), '<textarea name="description" rows="3" maxlength="2000"></textarea>')}
<div class="g3">
{ui.field(t(req, "board.deadline"), '<input type="date" name="deadline">')}
{ui.field(t(req, "board.notification"), f'<select name="notify">{notify}</select>')}
{ui.field(t(req, "task.assignee"), f'<select name="assignee">{people}</select>')}
</div>
<div class="fld"><span>{esc(t(req, "board.task_tags"))}</span><p class="muted center">{esc(t(req, "board.no_tags"))}</p></div>
<div class="form-actions"><button type="button" class="btn ghost" data-close-dialog>{esc(t(req, "common.cancel"))}</button>
<button class="btn">{esc(t(req, "board.create"))}</button></div>
</form></dialog>"""


@route(r"/boards/(?P<bid>\d+)")
def board_view(req, bid):
    u = req.user
    b = _board(int(bid))
    depts = perms.board_dept_ids(b)
    require(perms.can_view_board(u, b, depts))
    cols = _columns(b["id"])
    manage = perms.can_manage_board(u, b, depts)
    add_depts = perms.card_dept_choices(u, depts)
    tasks = [x for x in db.q("""SELECT t.*, a.full_name aname FROM tasks t LEFT JOIN users a ON a.id=t.assignee_id
                                WHERE t.board_id=? AND t.archived_at IS NULL ORDER BY t.position, t.id""", (b["id"],)) if perms.can_view_task(u, x)]
    col_ids = {c["id"] for c in cols}
    att = files.counts("task", [x["id"] for x in tasks])
    by_col = {}
    for x in tasks:
        cid = x["column_id"] if x["column_id"] in col_ids else (cols[0]["id"] if cols else None)
        by_col.setdefault(cid, []).append(x)
    all_d = {d["id"]: d for d in db.q("SELECT * FROM departments")}
    dept_sel = ""
    if len(add_depts) > 1:
        primary = perms.primary_dept(u)
        opts = sorted((all_d[i] for i in add_depts if i in all_d), key=lambda d: d["name"])
        dept_sel = (f'<select name="department" aria-label="{esc(t(req, "common.department"))}">'
                    f'{ui.options(opts, primary["id"] if primary else None)}</select>')
    sections = []
    for i, c in enumerate(cols):
        items = by_col.get(c["id"], [])
        cards = "".join(_card(req, x, cols, perms.can_change_task_status(u, x), perms.can_edit_task(u, x), att.get(x["id"], (None, 0))) for x in items)
        add = ""
        if add_depts:
            add = (f'<details class="addcard"><summary>+ {esc(t(req, "board.add_card"))}</summary>'
                   f'<form method="post" action="{esc(link(req, "/boards/%d/cards" % b["id"]))}">{ui.csrf_input(req)}'
                   f'<input type="hidden" name="column" value="{c["id"]}">'
                   f'<textarea name="title" rows="2" required maxlength="200" placeholder="{esc(t(req, "board.card_ph"))}"></textarea>'
                   f'{dept_sel}<button class="btn sm">{esc(t(req, "board.add"))}</button></form></details>')
        cmenu = _column_menu(req, c, i, len(cols), len(items)) if manage else ""
        color = TYPE_COLOR.get(c["type"], "#888")
        cimg = files.image("column", c["id"])
        cimg_html = f'<img class="col-img" src="/files/{esc(cimg["token"])}" alt="" loading="lazy">' if cimg else ""
        cmeta = []
        if c["deadline"]:
            cmeta.append(ui.due(req, c["deadline"]))
        if c["assignee_id"]:
            an = db.q1("SELECT full_name FROM users WHERE id=?", (c["assignee_id"],))
            if an:
                cmeta.append(f'<span class="bc-av" title="{esc(t(req, "task.assignee"))}: {esc(an["full_name"])}">{esc(an["full_name"][:1])}</span>')
        if c["notify"] and c["deadline"]:
            cmeta.append(f'<span title="{esc(t(req, "task.notify"))}">🔔</span>')
        cmeta_html = f'<div class="col-meta">{"".join(cmeta)}</div>' if cmeta else ""
        cdesc = f'<p class="col-desc">{esc(c["description"])}</p>' if c["description"] else ""
        sections.append(f"""<section class="bcol" style="--k:{color}" data-col="{c["id"]}">
<header><span class="bc-ic" aria-hidden="true">{TYPE_ICON.get(c["type"], "")}</span><h3>{esc(c["title"])}</h3><b class="bc-n">{len(items)}</b>{cmenu}</header>
{cimg_html}{cdesc}{cmeta_html}
<div class="bcards" data-dropzone data-col="{c["id"]}">{cards}</div>
{add}
</section>""")
    if manage:
        sections.append(f'<button type="button" class="bcol bcol-add" data-open-dialog="addcol">+ {esc(t(req, "board.add_column"))}</button>')
    chips = " ".join(ui.dept_chip(all_d[i]) for i in sorted(depts) if i in all_d)
    pct = _progress(b["id"])
    own = db.q1("SELECT full_name FROM users WHERE id=?", (b["owner_id"] or b["creator_id"],))
    hl, spent, cost = board_health(b)
    budget = b["hours_budget"] or 0
    hrs = f'{spent:g}' + (f' / {budget:g}' if budget else "")
    info = (f'<div class="bhead">{chips}<span class="muted">{esc(t(req, "board.owner"))}: <b>{esc(own["full_name"] if own else "—")}</b></span>'
            f'<span class="muted">{esc(t(req, "goal.label"))}: {goals.html(req, b)}</span>'
            f'<span class="health h-{hl}">{esc(t(req, "health." + hl))}</span>'
            f'<span class="muted">{esc(t(req, "board.hours"))}: <b class="{"bad" if budget and spent > budget else ""}">{esc(hrs)}</b>'
            + (f' · {esc(money(cost))}' if any(perms.can_see_costs(u, d) for d in depts) or perms.gives_tasks(u) else "") + '</span>'
            f'<span class="muted">{esc(t(req, "board.deadline"))}: '
            f'{ui.due(req, b["deadline"]) if b["deadline"] else esc(t(req, "board.no_deadline"))}</span>'
            f'<span class="pbar inline"><small>{pct}%</small><i><b style="width:{pct}%"></b></i></span>'
            f'<span class="muted small">{esc(t(req, "board.drag_hint"))}</span></div>')
    board = (f'<div class="board" data-board="{b["id"]}" data-csrf="{esc(req.session["csrf"])}" '
             f'data-move="{esc(link(req, "/tasks/0/move"))}">{"".join(sections)}</div>')
    act = f'<a class="btn ghost" href="{esc(link(req, "/tasks"))}">← {esc(t(req, "board.go_back"))}</a>'
    if manage:
        act += (f'<a class="btn ghost" href="{esc(link(req, "/boards/%d/edit" % b["id"]))}">{esc(t(req, "common.edit"))}</a>'
                f'<a class="btn" href="{esc(link(req, "/boards/%d?add=col" % b["id"]))}" data-open-dialog="addcol">+ {esc(t(req, "board.add_column"))}</a>')
    dialog = _add_column_dialog(req, b) if manage else ""
    return ui.layout(req, b["name"], info + board + dialog, act)


# =====================================================================
#  USTUNLAR
# =====================================================================
@route(r"/boards/(?P<bid>\d+)/columns", methods=("POST",))
def column_add(req, bid):
    u = req.user
    b = _board(int(bid))
    require(perms.can_manage_board(u, b))
    title, typ = req.f("title")[:60], req.f("type")
    desc, deadline = req.f("description")[:2000], req.f("deadline") or None
    notify = 1 if req.f("notify", "1") == "1" else 0
    assignee = req.fi("assignee")
    plan, ferr = files.validate_form(req, allow_files=False)
    bad = (not title or typ not in COL_TYPES or (deadline and not valid_date(deadline)) or ferr
           or (assignee and assignee not in {p["id"] for p in _board_people(b)}))
    if bad:
        raise Redirect(link(req, f"/boards/{b['id']}?add=col&err=" + (ferr or "err.invalid")))
    pos = db.q1("SELECT COALESCE(MAX(position), -1) + 1 p FROM board_columns WHERE board_id=?", (b["id"],))["p"]
    cid = db.ex("""INSERT INTO board_columns(board_id, title, type, position, description, deadline, notify, assignee_id, created_at)
                   VALUES (?,?,?,?,?,?,?,?,?)""", (b["id"], title, typ, pos, desc, deadline, notify, assignee, db.now()))
    files.apply(plan, "column", cid, u["id"])
    db.audit(u["id"], "BoardColumn", cid, None, {"board_id": b["id"], "title": title, "type": typ, "deadline": deadline,
                                                "assignee_id": assignee, "notify": notify})
    if assignee and assignee != u["id"] and notify:
        db.notify(assignee, t("uz", "board.col_assigned", title=title, board=b["name"]), f"/boards/{b['id']}")
    raise Redirect(_back(req, b))


@route(r"/boards/columns/(?P<cid>\d+)/edit", methods=("POST",))
def column_edit(req, cid):
    u = req.user
    c = _column(int(cid))
    b = _board(c["board_id"])
    require(perms.can_manage_board(u, b))
    title, typ = req.f("title")[:60], req.f("type")
    if not title or typ not in COL_TYPES:
        raise Redirect(link(req, f"/boards/{b['id']}?err=err.invalid"))
    db.ex("UPDATE board_columns SET title=?, type=? WHERE id=?", (title, typ, c["id"]))
    if typ != c["type"]:  # ustun turi o'zgarsa - undagi kartalar holati ham
        db.ex("UPDATE tasks SET status=?, updated_at=? WHERE column_id=?", (TYPE_STATUS[typ], db.now(), c["id"]))
    db.audit(u["id"], "BoardColumn", c["id"], dict(c), {"title": title, "type": typ})
    raise Redirect(_back(req, b))


@route(r"/boards/columns/(?P<cid>\d+)/move", methods=("POST",))
def column_move(req, cid):
    u = req.user
    c = _column(int(cid))
    b = _board(c["board_id"])
    require(perms.can_manage_board(u, b))
    ids = [x["id"] for x in _columns(b["id"])]
    i = ids.index(c["id"])
    j = i - 1 if req.f("dir") == "left" else i + 1
    if 0 <= j < len(ids):
        ids[i], ids[j] = ids[j], ids[i]
        conn = db.get()
        conn.executemany("UPDATE board_columns SET position=? WHERE id=?", [(k, x) for k, x in enumerate(ids)])
        conn.commit()
    raise Redirect(_back(req, b))


@route(r"/boards/columns/(?P<cid>\d+)/delete", methods=("POST",))
def column_delete(req, cid):
    u = req.user
    c = _column(int(cid))
    b = _board(c["board_id"])
    require(perms.can_manage_board(u, b))
    if db.q1("SELECT 1 FROM tasks WHERE column_id=? LIMIT 1", (c["id"],)):
        raise Redirect(link(req, f"/boards/{b['id']}?err=board.err_col_not_empty"))
    if db.q1("SELECT COUNT(*) n FROM board_columns WHERE board_id=?", (b["id"],))["n"] <= 1:
        raise Redirect(link(req, f"/boards/{b['id']}?err=board.err_last_col"))
    db.ex("DELETE FROM board_columns WHERE id=?", (c["id"],))
    db.audit(u["id"], "BoardColumn", c["id"], dict(c), None)
    raise Redirect(_back(req, b))


# =====================================================================
#  KARTALAR: qo'shish, ko'chirish (drag & drop), o'chirish
# =====================================================================
@route(r"/boards/(?P<bid>\d+)/cards", methods=("POST",))
def card_add(req, bid):
    u = req.user
    b = _board(int(bid))
    depts = perms.board_dept_ids(b)
    require(perms.can_view_board(u, b, depts))
    choices = perms.card_dept_choices(u, depts)
    require(bool(choices))
    c = db.q1("SELECT * FROM board_columns WHERE id=? AND board_id=?", (req.fi("column"), b["id"]))
    if not c:
        raise HTTPError(404)
    title = " ".join(req.f("title").split())[:200]
    if not title:
        raise Redirect(link(req, f"/boards/{b['id']}?err=board.err_card_title"))
    dep = req.fi("department")
    if dep not in choices:
        primary = perms.primary_dept(u)
        dep = primary["id"] if primary and primary["id"] in choices else min(choices)
    pos = db.q1("SELECT COALESCE(MAX(position), -1) + 1 p FROM tasks WHERE column_id=?", (c["id"],))["p"]
    now = db.now()
    # Bo'limga a'zo bo'lmagan rahbar (CEO) kartani o'ziga emas - ijrochisiz qo'shadi, keyin xodimga biriktiradi
    assignee = u["id"] if dep in perms.member_dept_ids(u) else None
    tid = db.ex("""INSERT INTO tasks(title, description, department_id, assignee_id, creator_id, status, priority,
                   board_id, column_id, position, seat_id, bottleneck_id, client_id, venture_id, created_at, updated_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (title, "", dep, assignee, u["id"], TYPE_STATUS[c["type"]], "normal", b["id"], c["id"], pos,
                 b["seat_id"], b["bottleneck_id"], b["client_id"], b["venture_id"], now, now))   # maqsad - loyihadan
    db.audit(u["id"], "Task", tid, None, {"title": title, "board_id": b["id"], "column": c["title"], "department_id": dep})
    raise Redirect(_back(req, b))


def move_task(req, u, x, c, before=None, hours=None, reason=""):
    """Kartani ustunga o'tkazadi (holat ustun turidan olinadi), tartibni yangilaydi, bildirishnoma yuboradi.
    Qoidalar (kim, nima talab qilinadi) - chaqiruvchi taskflow.check() bilan tekshiradi."""
    ids = [r["id"] for r in db.q("SELECT id FROM tasks WHERE column_id=? AND id!=? AND archived_at IS NULL ORDER BY position, id",
                                 (c["id"], x["id"]))]
    ids.insert(ids.index(before) if before in ids else len(ids), x["id"])
    status = TYPE_STATUS[c["type"]]
    taskflow.apply(u, x, c["type"], hours, reason)
    db.ex("UPDATE tasks SET column_id=?, status=?, updated_at=? WHERE id=?", (c["id"], status, db.now(), x["id"]))
    _renumber(ids)
    if c["id"] != x["column_id"]:
        old = db.q1("SELECT title FROM board_columns WHERE id=?", (x["column_id"],)) if x["column_id"] else None
        db.audit(u["id"], "Task", x["id"], {"column": old["title"] if old else None, "status": x["status"]},
                 {"column": c["title"], "status": status})
        if c["type"] in SYNC_TYPES:
            sync_request_done(u, x)
        for p in {x["assignee_id"], x["creator_id"], x["reviewer_id"]} - {u["id"], None}:
            extra = f"\n{reason.strip()}" if reason and c["type"] in taskflow.NEED_REASON else ""
            db.notify(p, t(_lang(p), "notif.task_moved", name=u["full_name"], title=x["title"], col=c["title"]) + extra, f"/tasks/{x['id']}")


@route(r"/tasks/(?P<tid>\d+)/move", methods=("POST",))
def task_move(req, tid):
    u = req.user
    x = db.q1("SELECT * FROM tasks WHERE id=?", (int(tid),))
    if not x or not x["board_id"] or x["archived_at"]:
        raise HTTPError(404)
    require(perms.can_change_task_status(u, x))
    c = db.q1("SELECT * FROM board_columns WHERE id=? AND board_id=?", (req.fi("column"), x["board_id"]))
    if not c:
        raise HTTPError(404)
    fetch = req.environ.get("HTTP_X_REQUESTED_WITH") == "fetch"
    hours, reason = taskflow.step_inputs(req)
    try:
        taskflow.check(req, u, x, c["type"], hours, reason)
    except taskflow.StepError as e:
        if fetch:
            return taskflow.error_response(e)
        raise Redirect(link(req, f"/tasks/{x['id']}?err={e.key}"))
    move_task(req, u, x, c, req.fi("before"), hours, reason)
    if fetch:
        return Response("", 204)
    back = req.f("back")
    if back == "my":
        raise Redirect(link(req, "/tasks/my?ok=common.saved"))
    raise Redirect(link(req, f"/tasks/{x['id']}?ok=common.saved" if back == "task" else f"/boards/{x['board_id']}"))


@route(r"/tasks/(?P<tid>\d+)/status", methods=("POST",))
def task_status_drop(req, tid):
    """"Barcha vazifalar" doskasida sudrab tashlash: holat o'zgaradi. Loyihadagi karta - shu holatdagi birinchi ustunga o'tadi."""
    u = req.user
    x = db.q1("SELECT * FROM tasks WHERE id=?", (int(tid),))
    if not x or x["archived_at"]:
        raise HTTPError(404)
    require(perms.can_change_task_status(u, x))
    st = req.f("status")
    if st not in ("todo", "in_progress", "review", "done"):
        raise HTTPError(400)
    hours, reason = taskflow.step_inputs(req)
    if x["board_id"]:
        cols = db.q("SELECT * FROM board_columns WHERE board_id=? ORDER BY position, id", (x["board_id"],))
        cur = next((c for c in cols if c["id"] == x["column_id"]), None)
        if not (cur and TYPE_STATUS[cur["type"]] == st):
            want = taskflow.STATUS_TYPE[st]
            c = next((c for c in cols if c["type"] == want), None) or next((c for c in cols if TYPE_STATUS[c["type"]] == st), None)
            if not c:
                raise HTTPError(409)
            try:
                taskflow.check(req, u, x, c["type"], hours, reason)
            except taskflow.StepError as e:
                return taskflow.error_response(e)
            move_task(req, u, x, c, None, hours, reason)
    elif st != x["status"]:
        try:
            taskflow.check(req, u, x, taskflow.STATUS_TYPE[st], hours, reason)
        except taskflow.StepError as e:
            return taskflow.error_response(e)
        taskflow.apply(u, x, taskflow.STATUS_TYPE[st], hours, reason)
        db.ex("UPDATE tasks SET status=?, updated_at=? WHERE id=?", (st, db.now(), x["id"]))
        db.audit(u["id"], "Task", x["id"], {"status": x["status"]}, {"status": st})
        if st in ("review", "done"):
            sync_request_done(u, x)
    if req.environ.get("HTTP_X_REQUESTED_WITH") == "fetch":
        return Response("", 204)
    raise Redirect(link(req, "/tasks/all"))


_BACKS = ("/tasks/all", "/tasks/archive")


def _task_back(req, x):
    b = req.f("back")
    if b in _BACKS:
        return b
    return f"/boards/{x['board_id']}" if x["board_id"] and not x["archived_at"] else "/tasks/all"


def archived_from(x, back=""):
    """Qayerdan arxivlangan: "loyiha › ustun" yoki "Barcha vazifalar" (nomlar keyin o'zgarsa ham shu holicha qoladi)."""
    if x["board_id"]:
        b = db.q1("SELECT name FROM boards WHERE id=?", (x["board_id"],))
        c = db.q1("SELECT title FROM board_columns WHERE id=?", (x["column_id"],)) if x["column_id"] else None
        return " › ".join(p for p in ((b["name"] if b else ""), (c["title"] if c else "")) if p)[:200]
    return ""


@route(r"/tasks/(?P<tid>\d+)/archive", methods=("POST",))
def task_archive(req, tid):
    """Arxivga qo'shish yoki arxivdan qaytarish. Arxivdagi vazifa doska, ro'yxat, hisoblagich va eslatmalarda ko'rinmaydi."""
    u = req.user
    x = db.q1("SELECT * FROM tasks WHERE id=?", (int(tid),))
    if not x:
        raise HTTPError(404)
    require(perms.can_edit_task(u, x))
    restore = req.f("action") == "restore"
    if restore and x["archived_at"]:
        db.ex("UPDATE tasks SET archived_at=NULL, archived_by=NULL, updated_at=? WHERE id=?", (db.now(), x["id"]))
        db.audit(u["id"], "Task", x["id"], {"archived": True}, {"archived": False})
        msg = "task.restored"
    elif not restore and not x["archived_at"]:
        db.ex("UPDATE tasks SET archived_at=?, archived_by=?, archived_from=?, updated_at=? WHERE id=?",
              (db.now(), u["id"], archived_from(x, req.f("back")), db.now(), x["id"]))
        db.audit(u["id"], "Task", x["id"], {"archived": False}, {"archived": True})
        msg = "task.archived_ok"
    else:
        msg = "common.saved"
    back = req.f("back") if req.f("back") in _BACKS else (f"/boards/{x['board_id']}" if x["board_id"] else "/tasks/all")
    if restore and not req.f("back"):
        back = f"/tasks/{x['id']}"
    raise Redirect(link(req, back + "?ok=" + msg))


@route(r"/tasks/(?P<tid>\d+)/delete", methods=("POST",))
def task_delete(req, tid):
    u = req.user
    x = db.q1("SELECT * FROM tasks WHERE id=?", (int(tid),))
    if not x:
        raise HTTPError(404)
    require(perms.can_delete_task(u, x))
    back = _task_back(req, x)
    own_fresh = x["creator_id"] == u["id"] and perms._age_min(x["created_at"]) <= perms.DELETE_WINDOW_MIN
    reason = req.f("reason")[:300]
    if not own_fresh and len(reason) < 5:                 # admin: sabab majburiy
        raise Redirect(link(req, back + "?err=flow.err_delete_reason"))
    # Ish vaqti yozilgan yoki ariza bilan bog'langan vazifa xarajat va tarix uchun saqlanadi - uni arxivlash mumkin
    if x["request_id"] or db.q1("SELECT 1 FROM timelogs WHERE task_id=? UNION ALL SELECT 1 FROM requests WHERE task_id=? LIMIT 1",
                                (x["id"], x["id"])):
        raise Redirect(link(req, back + "?err=board.err_delete_logged"))
    files.delete_for("task", x["id"])
    db.ex("DELETE FROM task_notes WHERE task_id=?", (x["id"],))
    db.ex("DELETE FROM tasks WHERE id=?", (x["id"],))
    db.audit(u["id"], "Task", x["id"], dict(x), {"deleted_reason": reason} if reason else None)
    raise Redirect(link(req, back + "?ok=common.deleted"))
