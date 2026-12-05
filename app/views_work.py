"""Arizalar (ish va pul so'rovi), vazifalar, venturelar (portfel, ko'rik), hisobotlar (soat, xarajat, P&L), ruxsatlar jadvali."""
import re

from . import db, files, goals, perms, perms_v2, taskflow, ui
from .i18n import t
from .perms import require
from .views_files import attachments_html, upload_fields
from .web import HTTPError, Redirect, csv_response, esc, hours, link, money, qs, route, safe_int, valid_date

PRIOS = ("low", "normal", "high", "urgent")
TASK_ST = ("todo", "in_progress", "review", "done")
TASK_NOTIFY = ("off", "0", "1", "3")  # muddatdan necha kun oldin eslatish
REQ_ST = ("new", "accepted", "in_progress", "done", "closed", "rejected", "cancelled")


def _get(table, i):
    r = db.q1(f"SELECT * FROM {table} WHERE id=?", (i,))
    if not r:
        raise HTTPError(404)
    return r


def _dept_heads(dept_id):
    return [r["user_id"] for r in db.q("SELECT user_id FROM memberships WHERE department_id=? AND is_head=1", (dept_id,))]


def _user_name(uid):
    r = db.q1("SELECT full_name FROM users WHERE id=?", (uid,)) if uid else None
    return r["full_name"] if r else "—"


def mini_av(uid, name, avatar, color="var(--accent)"):
    """Kichik dumaloq avatar (task/loyiha kartalari uchun) - rasm bo'lsa rasm, bo'lmasa bosh harflar."""
    if avatar and files.avatar_ok(avatar):
        return f'<img class="mini-av" src="/users/{int(uid)}/avatar?v={esc(str(avatar)[:8])}" alt="" loading="lazy">'
    ini = "".join(p[:1] for p in (name or "?").split()[:2]).upper() or "?"
    return f'<span class="mini-av ini" style="--c:{esc(color)}">{esc(ini)}</span>'


def assignee_chip(r):
    """Mas'ul: kichik avatar + ism (yo'q bo'lsa —)."""
    if not r["assignee_id"]:
        return f'<span class="mini-who muted">— </span>'
    av = r["aav"] if "aav" in r.keys() else None
    return f'<span class="mini-who">{mini_av(r["assignee_id"], r["aname"], av)}<span>{esc(r["aname"] or "")}</span></span>'


def _my_depts(u):
    if perms.gives_tasks(u):
        return db.q("SELECT * FROM departments WHERE is_active=1 ORDER BY name")
    return db.q("""SELECT d.* FROM memberships m JOIN departments d ON d.id=m.department_id
                   WHERE m.user_id=? AND d.is_active=1 ORDER BY m.is_primary DESC, d.name""", (u["id"],))


def _giver_only(u):
    """Hech qaysi bo'limga a'zo bo'lmagan rahbar (CEO/admin): unga vazifa berilmaydi, u faqat vazifa beradi."""
    return perms.gives_tasks(u) and not perms.member_dept_ids(u)


def _venture_ok(u, vid):
    """Loyiha mavjud va foydalanuvchi uni ko'ra oladi."""
    v = db.q1("SELECT * FROM ventures WHERE id=?", (vid,))
    return bool(v) and perms.can_view_venture(u, v)


TASK_SIZES = ("S", "M", "L")
SIZE_POINTS = {"S": 1, "M": 2, "L": 4}


def task_points(size):
    """Ball: S=1, M=2, L=4; hajm berilmagan eski vazifa - 1."""
    return SIZE_POINTS.get(size or "", 1)


def task_tabs(req, active):
    """Vazifalar bo'limidagi tablar: menga tegishlilar, doskalar (loyihalar) va barcha vazifalar."""
    n = my_action_count(req.user)
    items = [("/tasks/my", "task.tab_my", n), ("/tasks", "board.tab_boards", 0), ("/tasks/all", "board.tab_all", 0)]
    return '<div class="tabs">' + "".join(
        f'<a class="{"on" if href == active else ""}" href="{esc(link(req, href))}">{esc(t(req, key))}'
        + (f' <b class="nb">{c}</b>' if c else "") + "</a>" for href, key, c in items) + "</div>"


# ---------------- Menga: mobil uchun asosiy ekran ----------------
MY_GROUPS = ("review", "new", "fix", "doing", "waiting")


def my_inbox(u):
    """Menga tegishli faol vazifalar guruhlarda: tekshirishim kerak, yangi, qaytarilgan, qilyapman, tekshiruvda."""
    heads = [r["department_id"] for r in db.q("SELECT department_id FROM memberships WHERE user_id=? AND is_head=1", (u["id"],))]
    dsql = f" OR (t.department_id IN ({','.join(str(int(i)) for i in heads)}) AND t.assignee_id IS NOT NULL)" if heads else ""
    rows = db.q(f"""SELECT t.*, c.type ctype, b.name bname, b.color bcolor, a.full_name aname, a.avatar aav
                    FROM tasks t LEFT JOIN board_columns c ON c.id=t.column_id LEFT JOIN boards b ON b.id=t.board_id
                    LEFT JOIN users a ON a.id=t.assignee_id
                    WHERE t.archived_at IS NULL AND (t.assignee_id=? OR t.creator_id=? OR t.reviewer_id=?{dsql})
                    ORDER BY CASE WHEN t.due_date IS NULL OR t.due_date='' THEN 1 ELSE 0 END, t.due_date, t.id DESC""",
                 (u["id"], u["id"], u["id"]))
    out = {k: [] for k in MY_GROUPS}
    for x in rows:
        cur = x["ctype"] or taskflow.STATUS_TYPE.get(x["status"], "assigned")
        if cur in ("approved", "dropped"):
            continue
        if x["assignee_id"] == u["id"]:
            if cur == "return_fixes":
                out["fix"].append((x, cur))
            elif cur == "assigned" and not x["accepted_at"] and x["creator_id"] != u["id"]:
                out["new"].append((x, cur))
            elif cur in taskflow.DONE_TYPES:
                (out["review"] if x["creator_id"] == u["id"] else out["waiting"]).append((x, cur))
            else:
                out["doing"].append((x, cur))
        elif cur in taskflow.DONE_TYPES and perms.can_review_task(u, x):
            out["review"].append((x, cur))
    return out


def my_action_count(u):
    """Harakat kutayotganlar: tekshirish, yangi va qaytarilgan vazifalar (menyu nishoni)."""
    g = my_inbox(u)
    return len(g["review"]) + len(g["new"]) + len(g["fix"])


@route("/tasks/my")
def tasks_my(req):
    u = req.user
    g = my_inbox(u)
    csrf = ui.csrf_input(req)
    today = db.today()
    icons = {"review": "🔍", "new": "📥", "fix": "↩", "doing": "▶", "waiting": "⏳"}

    def quick(x, cur):
        """Kiritish kerak bo'lmagan keyingi qadam - shu yerning o'zida bitta bosish bilan."""
        if x["assignee_id"] != u["id"] or not perms.can_change_task_status(u, x):
            return ""
        nxt = "acknowledged" if (cur == "assigned" and not x["accepted_at"] and x["board_id"] and x["creator_id"] != u["id"]) else \
              "in_progress" if cur in ("assigned", "acknowledged", "return_fixes") else ""
        if not nxt:
            return ""
        if x["board_id"]:
            col = db.q1("SELECT id FROM board_columns WHERE board_id=? AND type=? ORDER BY position LIMIT 1", (x["board_id"], nxt))
            if not col:
                return ""
            act, field, val = f"/tasks/{x['id']}/move", "column", col["id"]
        else:
            act, field, val = f"/tasks/{x['id']}", "status", "in_progress"
        return (f'<form method="post" action="{esc(link(req, act))}">{csrf}<input type="hidden" name="back" value="my">'
                f'<button class="btn sm" name="{field}" value="{val}">{"✋" if nxt == "acknowledged" else "▶"} {esc(t(req, "flow.btn." + nxt))}</button></form>')

    def item(x, cur, grp):
        due = x["due_date"] or ""
        late = due and due < today
        ck = db.q1("SELECT COUNT(*) n, COALESCE(SUM(done),0) d FROM task_checklist WHERE task_id=?", (x["id"],))
        meta = []
        if x["bname"]:
            meta.append(f'<span class="my-proj" style="--c:{esc(x["bcolor"] or "var(--accent)")}">{esc(x["bname"])}</span>')
        if due:
            meta.append(f'<span class="my-due{" late" if late else ""}">🕒 {esc(due[5:])}</span>')
        if ck["n"]:
            meta.append(f'<span>☑ {ck["d"]}/{ck["n"]}</span>')
        if grp == "review" and x["aname"]:
            meta.append(f'<span class="mini-who">{mini_av(x["assignee_id"], x["aname"], x["aav"])}{esc(x["aname"])}</span>')
        if x["visibility"] == "private":
            meta.append(f'<span class="my-priv" title="{esc(t(req, "task.vis_private"))}">🔒</span>')
        href = esc(link(req, f"/tasks/{x['id']}"))
        lbl = "my.open_new" if grp == "doing" and cur != "in_progress" else "my.open_" + grp
        go = "" if grp in ("waiting",) else f'<a class="btn sm ghost" href="{href}">{esc(t(req, lbl))} →</a>'
        return (f'<article class="my-item g-{grp}"><a class="my-t" href="{href}">{esc(x["title"])}</a>'
                f'<div class="my-meta">{"".join(meta)}</div><div class="my-acts">{quick(x, cur)}{go}</div></article>')

    secs = []
    for k in MY_GROUPS:
        if not g[k]:
            continue
        secs.append(f'<section class="my-sec"><h2><span>{icons[k]}</span>{esc(t(req, "my.g_" + k))}<b>{len(g[k])}</b></h2>'
                    f'<p class="muted">{esc(t(req, "my.h_" + k))}</p>' + "".join(item(x, cur, k) for x, cur in g[k]) + "</section>")
    body = "".join(secs) or f'<div class="my-empty">✨<p>{esc(t(req, "my.empty"))}</p></div>'
    act = (f'<a class="btn ghost" href="{esc(link(req, "/boards/new"))}">+ {esc(t(req, "board.new"))}</a>'
           f'<a class="btn ghost" href="{esc(link(req, "/tasks/new?mine=1"))}">+ {esc(t(req, "task.personal"))}</a>'
           f'<a class="btn" href="{esc(link(req, "/tasks/new"))}">+ {esc(t(req, "task.new"))}</a>')
    return ui.layout(req, t(req, "nav.tasks"), task_tabs(req, "/tasks/my") + f'<div class="my-wrap">{body}</div>', act)


def _default_dept(req):
    if req.dept_ctx and req.dept_ctx["id"] in perms.member_dept_ids(req.user):
        return req.dept_ctx["id"]
    p = perms.primary_dept(req.user)
    return p["id"] if p else None


# =====================================================================
#  ARIZALAR - bo'limlararo so'rovlar
# =====================================================================
@route("/requests")
def requests_list(req):
    """2.45 Messenger v2: So'rovlar - Mendan kutilmoqda / Yuborilgan / Bo'limim / Barchasi."""
    from . import rq2
    return rq2.list_page(req)


def _req_menu(req, u, r):
    """⋮ menyu: Nusxa olish (hamma) va O'chirish (faqat Founder/CEO)."""
    items = []
    if r["kind"] != "money" or perms.can_money_request(u):
        items.append(f'<a href="{esc(link(req, "/requests/new?copy=%d" % r["id"] + ("&kind=money" if r["kind"] == "money" else "")))}">⧉ {esc(t(req, "req.copy"))}</a>')
    if perms.can_delete_request(u):
        items.append(f'<form method="post" action="{esc(link(req, "/requests/%d/delete" % r["id"]))}" data-confirm="{esc(t(req, "req.delete_confirm"))}">'
                     f'{ui.csrf_input(req)}<button class="danger">🗑 {esc(t(req, "req.delete"))}</button></form>')
    if not items:
        return ""
    return (f'<details class="kmenu"><summary aria-label="{esc(t(req, "board.menu"))}">⋮</summary>'
            f'<div class="kmenu-pop">{"".join(items)}</div></details>')


@route(r"/requests/(?P<rid>\d+)/delete", methods=("POST",))
def request_delete(req, rid):
    """Arizani butunlay o'chirish (Founder/CEO). Izohlar, fayllar va kutilayotgan tasdiq ham ketadi; bog'liq vazifa qoladi."""
    u = req.user
    require(perms.can_delete_request(u))
    r = db.q1("SELECT * FROM requests WHERE id=?", (int(rid),))
    if not r:
        raise HTTPError(404)
    for a in db.q("SELECT * FROM attachments WHERE entity='request' AND entity_id=?", (r["id"],)):
        files.remove_file(a["token"])
    db.ex("DELETE FROM attachments WHERE entity='request' AND entity_id=?", (r["id"],))
    db.ex("UPDATE tasks SET request_id=NULL WHERE request_id=?", (r["id"],))
    if r["approval_id"]:
        db.ex("DELETE FROM approvals WHERE id=? AND status='pending'", (r["approval_id"],))
    db.ex("DELETE FROM notifications WHERE link=?", (f"/requests/{r['id']}",))
    db.ex("DELETE FROM requests WHERE id=?", (r["id"],))
    db.audit(u["id"], "Request", r["id"], dict(r), None)
    raise Redirect(link(req, "/requests?ok=req.deleted"))


@route("/requests/new", methods=("GET", "POST"))
def request_new(req):
    u = req.user
    # "Kimdan": avval o'z bo'limlari (asosiysi birinchi). Bo'limsiz rahbar - istalgan bo'lim nomidan.
    mine = db.q("""SELECT d.* FROM memberships m JOIN departments d ON d.id=m.department_id
                   WHERE m.user_id=? AND d.is_active=1 ORDER BY m.is_primary DESC, d.name""", (u["id"],))
    if not mine and perms.sees_all(u):
        mine = db.q("SELECT * FROM departments WHERE is_active=1 ORDER BY name")
    require(bool(mine))
    all_depts = ui.form_depts()
    ventures = [v for v in db.q("SELECT * FROM ventures WHERE status!='archived' ORDER BY name") if perms.can_view_venture(u, v)]
    err = ""
    fin = db.q1("SELECT id FROM departments WHERE code='finance' AND is_active=1")
    kind = "money" if (req.query.get("kind") or req.f("kind")) == "money" else "work"
    can_money = perms.can_money_request(u)
    if kind == "money":
        require(can_money)                    # pul so'rovi - faqat boshliq / Lead va yuqori
    else:
        from . import rq2
        tabs = ('<div class="tabs">' + "".join(
            f'<a class="{"on" if k == kind else ""}" href="{esc(link(req, "/requests/new" + ("?kind=money" if k == "money" else "")))}">'
            f'{esc(t(req, "req.kind." + k))}</a>' for k in (("work", "money") if can_money else ("work",))) + "</div>") if can_money else ""
        return rq2.new_page(req, tabs)
    vals = {"from": req.query.get("from") or _default_dept(req) or mine[0]["id"], "to": req.query.get("to") or (fin["id"] if kind == "money" and fin else None),
            "title": "", "description": "", "venture": req.query.get("venture"), "priority": "normal", "due": "", "amount": ""}
    src = db.q1("SELECT * FROM requests WHERE id=?", (safe_int(req.query.get("copy")) or 0,))
    if src and req.method == "GET" and perms.can_view_request(u, src):
        # Nusxa: mazmuni ko'chadi, holat/ijrochi/muddat - yangidan
        vals.update({"to": src["to_department_id"], "title": src["title"], "description": src["description"],
                     "venture": src["venture_id"], "priority": src["priority"], "amount": src["amount"] or ""})
        if src["from_department_id"] in {d["id"] for d in mine}:
            vals["from"] = src["from_department_id"]
    if req.method == "POST":
        vals = {"from": req.fi("from"), "to": req.fi("to"), "title": req.f("title"), "description": req.f("description"),
                "venture": req.fi("venture"), "priority": req.f("priority"), "due": req.f("due"), "amount": req.ff("amount", 0),
                "cc_founder": req.f("cc_founder") == "1", "cc_coo": req.f("cc_coo") == "1"}
        vals["description"] = vals["description"][:5000]
        if not vals["title"] or not vals["to"] or not vals["from"] or vals["priority"] not in PRIOS or len(vals["title"]) > 200:
            err = t(req, "err.invalid")
        elif kind == "money" and vals["amount"] <= 0:
            err = t(req, "req.err_amount")
        elif vals["due"] and not valid_date(vals["due"]):
            err = t(req, "err.date")
        elif vals["venture"] and vals["venture"] not in {v["id"] for v in ventures}:
            # Ko'rinmaydigan loyihani biriktirib, uni ko'rish huquqini "orttirib" olishga yo'l qo'yilmaydi
            err = t(req, "err.403")
        elif vals["from"] == vals["to"]:
            err = t(req, "req.err_same")
        elif not perms.can_create_request_from(u, vals["from"]):
            err = t(req, "err.403")
        elif not db.q1("SELECT id FROM departments WHERE id=? AND is_active=1", (vals["to"],)):
            err = t(req, "err.invalid")
        else:
            now = db.now()
            rid = db.ex("""INSERT INTO requests(number, title, description, from_department_id, to_department_id, requester_id,
                           venture_id, priority, due_date, status, kind, amount, cc_founder, cc_coo, created_at, updated_at)
                           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                        ("tmp-" + now + str(u["id"]), vals["title"], vals["description"], vals["from"], vals["to"], u["id"],
                         vals["venture"], vals["priority"], vals["due"] or None, "new", kind, vals["amount"] if kind == "money" else 0,
                         int(vals["cc_founder"]), int(vals["cc_coo"]), now, now))
            to = db.q1("SELECT * FROM departments WHERE id=?", (vals["to"],))
            number = f"{to['code'].upper()[:4]}-{rid:04d}"
            db.ex("UPDATE requests SET number=? WHERE id=?", (number, rid))
            r = db.q1("SELECT * FROM requests WHERE id=?", (rid,))
            db.audit(u["id"], "Request", rid, None, dict(r))
            if kind == "money":
                # Pul so'rovi -> Pul va tasdiqlar: chegara bo'yicha COO yoki Asoschi
                from . import approvals
                aid = approvals.create("money_request", f"{number}: {vals['title']}", vals["amount"], u["id"], "request", rid,
                                       venture_or_grant=bool(vals["venture"]))
                db.ex("UPDATE requests SET approval_id=? WHERE id=?", (aid, rid))
            frm = db.q1("SELECT name FROM departments WHERE id=?", (vals["from"],))["name"]
            sla = request_sla_hours(vals["priority"])
            for h in _dept_heads(vals["to"]) or [x["id"] for x in db.q("SELECT id FROM users WHERE role='admin'")]:
                db.notify(h, t(_lang(h), "notif.req_new", num=number, dept=frm, title=vals["title"])
                          + "\n" + t(_lang(h), "sla.notify", h=sla), f"/requests/{rid}")
            cc = set()
            if vals["cc_founder"]:
                cc |= set(_founder_ids())
            if vals["cc_coo"]:
                cc |= set(_coo_ids())
            for p in cc - {u["id"]}:
                db.notify(p, t(_lang(p), "notif.req_cc", num=number, dept=frm, title=vals["title"], name=u["full_name"]), f"/requests/{rid}")
            raise Redirect(link(req, f"/requests/{rid}?ok=req.sent"))
    prios = ui.opt_list([(p, t(req, "prio." + p)) for p in PRIOS], vals["priority"])
    if len(mine) == 1:
        d0 = mine[0]
        from_field = (f'<div class="fld"><span>{esc(t(req, "req.from"))}</span><div class="from-auto">{ui.dept_chip(d0)}'
                      f' <b>{esc(u["full_name"])}</b></div><input type="hidden" name="from" value="{d0["id"]}"></div>')
    else:
        from_field = ui.field(t(req, "req.from"), f'<select name="from" required>{ui.options(mine, vals["from"])}</select>',
                              t(req, "req.from_who", name=u["full_name"]))
    form = f"""<form method="post" class="card form">{ui.csrf_input(req)}
{f'<div class="flash err">{esc(err)}</div>' if err else ''}
<input type="hidden" name="kind" value="{kind}">
<p class="lead">{esc(t(req, "req.money_intro" if kind == "money" else "req.new_intro"))}</p>
{ui.field(t(req, "tx.amount") + " *", f'<input name="amount" type="number" min="1" step="1000" required value="{esc(vals["amount"])}">', t(req, "tx.out_hint", n=money(perms_v2.approval_threshold()))) if kind == "money" else ""}
<div class="g2">
{from_field}
{ui.field(t(req, "req.to"), f'<select name="to" required>{ui.options(all_depts, vals["to"], empty="—")}</select>')}
</div>
<div class="ccrow"><span class="fld-t">{esc(t(req, "req.cc"))}</span>
<label class="chk"><input type="checkbox" name="cc_founder" value="1"{" checked" if vals.get("cc_founder") else ""}> {esc(t(req, "req.cc_founder"))}</label>
<label class="chk"><input type="checkbox" name="cc_coo" value="1"{" checked" if vals.get("cc_coo") else ""}> {esc(t(req, "req.cc_coo"))}</label>
<em class="muted small">{esc(t(req, "req.cc_hint"))}</em></div>
{ui.field(t(req, "req.title"), f'<input name="title" required maxlength="200" value="{esc(vals["title"])}" placeholder="{esc(t(req, "req.title_ph"))}">')}
{ui.field(t(req, "common.description"), f'<textarea name="description" rows="5" placeholder="{esc(t(req, "req.desc_ph"))}">{esc(vals["description"])}</textarea>')}
<div class="g3">
{ui.field(t(req, "common.venture"), f'<select name="venture">{ui.options(ventures, vals["venture"], empty="—")}</select>')}
{ui.field(t(req, "common.priority"), f'<select name="priority">{prios}</select>')}
{ui.field(t(req, "common.due"), f'<input type="date" name="due" value="{esc(vals["due"])}">')}
</div>
<button class="btn">{esc(t(req, "req.send"))}</button></form>"""
    tabs = ('<div class="tabs">' + "".join(
        f'<a class="{"on" if k == kind else ""}" href="{esc(link(req, "/requests/new" + ("?kind=money" if k == "money" else "")))}">'
        f'{esc(t(req, "req.kind." + k))}</a>' for k in (("work", "money") if can_money else ("work",))) + "</div>")
    return ui.layout(req, t(req, "req.new"), tabs + form)


REQUEST_SLA = {"urgent": 4, "high": 24, "normal": 24, "low": 48}
REJECT_TYPES = ("no_capacity", "not_our_job", "unclear", "duplicate")
MIN_REJECT = 15


def request_sla_hours(priority):
    """Qabul qiluvchi bo'lim javob berishi kerak bo'lgan muddat (soat)."""
    return REQUEST_SLA.get(priority, 24)


def request_sla_deadline(r):
    from datetime import datetime, timedelta
    try:
        return datetime.fromisoformat(r["created_at"][:19]) + timedelta(hours=request_sla_hours(r["priority"]))
    except ValueError:
        return None


def _founder_ids():
    from . import ledger
    fid = ledger.founder_user_id()
    ids = [fid] if fid else []
    em = (db.setting("founder_email", "") or "").strip().lower()
    if em:
        ids += [r["id"] for r in db.q("SELECT id FROM users WHERE lower(email)=? AND is_active=1", (em,))]
    return sorted(set(ids))


def _coo_ids():
    """COO: rahbariyat (executive). Bo'lmasa - asoschi."""
    ids = [r["id"] for r in db.q("SELECT id FROM users WHERE role='executive' AND is_active=1")]
    return ids or _founder_ids()


def _lang(user_id):
    r = db.q1("SELECT lang FROM users WHERE id=?", (user_id,))
    return r["lang"] if r else "uz"


def _req_flow(req, r):
    steps = ["new", "accepted", "in_progress", "done", "closed"]
    if r["status"] in ("rejected", "cancelled"):
        return f'<div class="flow">{ui.status_badge(req, "req", r["status"])}</div>'
    idx = steps.index(r["status"])
    return '<div class="flow">' + "".join(
        f'<span class="{"done" if i < idx else "cur" if i == idx else ""}">{esc(t(req, ui.status_key("req", s)))}</span>'
        for i, s in enumerate(steps)) + "</div>"


def _next_step(req, r):
    """Ariza hozir kimni kutayotganini oddiy so'z bilan aytadi."""
    to = db.q1("SELECT name FROM departments WHERE id=?", (r["to_department_id"],))["name"]
    key = {"new": "next.new", "accepted": "next.accepted", "in_progress": "next.in_progress", "done": "next.done"}.get(r["status"])
    if not key:
        return ""
    who = {"new": t(req, "next.head_of", dept=to), "accepted": _user_name(r["assignee_id"]),
           "in_progress": _user_name(r["assignee_id"]), "done": _user_name(r["requester_id"])}[r["status"]]
    mine = ((r["status"] == "new" and perms.can_accept_request(req.user, r)) or
            (r["status"] in ("accepted", "in_progress") and r["assignee_id"] == req.user["id"]) or
            (r["status"] == "done" and perms.can_close_request(req.user, r)))
    cls = "next mine" if mine else "next"
    lead = t(req, "next.you") if mine else t(req, "next.waiting", who=who)
    return f'<div class="{cls}"><b>{esc(lead)}</b> {esc(t(req, key))}</div>'


@route(r"/requests/(?P<rid>\d+)")
def request_detail(req, rid):
    """Eski havolalar (bildirishnoma, Telegram): ro'yxat ichidagi tortmada ochiladi."""
    from . import rq2
    return rq2.open_request(req, int(rid))


@route(r"/requests/(?P<rid>\d+)/action", methods=("POST",))
def request_action(req, rid):
    from . import rq2
    return rq2.action(req, int(rid))


# =====================================================================
#  VAZIFALAR
# =====================================================================
def sync_request_done(u, task):
    """Ariza bilan bog'langan vazifa bajarilsa (tekshiruv/tayyor) - ariza ham bajarildi bo'ladi, arizachi xabardor qilinadi."""
    if not task["request_id"]:
        return
    r = db.q1("SELECT * FROM requests WHERE id=?", (task["request_id"],))
    if r and r["status"] in ("accepted", "in_progress"):
        from . import rq2
        now = db.now()
        db.ex("UPDATE requests SET status='done', done_at=?, stage_changed_at=?, updated_at=? WHERE id=?", (now, now, now, r["id"]))
        rq2.recompute(r["id"])
        rq2.event(r["id"], u["id"], "marked_done", "in_progress", "to_confirm", note="task")
        db.audit(u["id"], "Request", r["id"], {"status": r["status"]}, {"status": "done"})
        rq2.notify([r["requester_id"]], "rq.n_done", r, u["id"])


@route("/tasks/all")
def tasks_list(req):
    u = req.user
    dept = str(safe_int(req.query.get("dept"), "")) if req.query.get("dept") else (str(req.dept_ctx["id"]) if req.dept_ctx else "")
    venture = str(safe_int(req.query.get("venture"), "")) if req.query.get("venture") else ""
    mine = req.query.get("mine", "")
    given = req.query.get("given", "")
    where, args = ["t.archived_at IS NULL"], []
    if dept:
        where.append("t.department_id=?"); args.append(int(dept))
    if venture:
        where.append("t.venture_id=?"); args.append(int(venture))
    if mine:
        where.append("t.assignee_id=?"); args.append(u["id"])
    bn = safe_int(req.query.get("bn"))
    if bn:
        where.append("(t.bottleneck_id=? OR t.board_id IN (SELECT id FROM boards WHERE bottleneck_id=?))"); args += [bn, bn]
    if req.query.get("blocked"):
        where.append("t.blocked_at IS NOT NULL")
    if given:
        where.append("t.creator_id=? AND COALESCE(t.assignee_id, 0)!=?"); args += [u["id"], u["id"]]
    rows = db.q(f"""SELECT t.*, d.name dname, d.color, v.name vname, a.full_name aname, a.avatar aav FROM tasks t
                    JOIN departments d ON d.id=t.department_id LEFT JOIN ventures v ON v.id=t.venture_id
                    LEFT JOIN users a ON a.id=t.assignee_id WHERE {' AND '.join(where)}
                    ORDER BY CASE t.priority WHEN 'urgent' THEN 0 WHEN 'high' THEN 1 WHEN 'normal' THEN 2 ELSE 3 END,
                    COALESCE(t.due_date,'9999') LIMIT 500""", args)
    rows = [r for r in rows if perms.can_view_task(u, r)]
    from .views_boards import _menu, task_actions
    cols = []
    for st in TASK_ST:
        items = ""
        for r in rows:
            if r["status"] != st:
                continue
            can_move = perms.can_change_task_status(u, r)
            menu = ""
            if perms.can_edit_task(u, r):
                menu = _menu(req, t(req, "board.menu"),
                             f'<a href="{esc(link(req, "/tasks/%d/edit" % r["id"]))}">{esc(t(req, "common.edit"))}</a>'
                             + task_actions(req, r, "/tasks/all"))
            drag = ' draggable="true"' if can_move else ""
            priv = '<span class="kc-priv" title="' + esc(t(req, "task.vis_private")) + '">🔒</span>' if r["visibility"] == "private" else ""
            vtag = " · " + esc(r["vname"]) if r["vname"] else ""
            items += (f'<article class="kc" data-task="{r["id"]}"{drag}>'
                      f'<div class="kc-top"><a class="kc-t" href="{esc(link(req, "/tasks/%d" % r["id"]))}">{esc(r["title"])}</a>{menu}</div>'
                      f'<div>{ui.dept_chip({"name": r["dname"], "color": r["color"]})} {ui.prio_badge(req, r["priority"])} {priv}</div>'
                      f'<small class="kc-who">{assignee_chip(r)}{vtag}</small>'
                      f'{ui.due(req, r["due_date"], r["status"] == "done") if r["due_date"] else ""}</article>')
        n = sum(1 for r in rows if r["status"] == st)
        cols.append(f'<div class="kcol" data-status="{st}"><h3>{esc(t(req, "task." + st))} <small class="kc-n">{n}</small></h3>'
                    f'<div class="kc-zone" data-kzone>{items}</div></div>')
    vis = [d for d in db.q("SELECT * FROM departments ORDER BY name") if d["id"] in perms.visible_department_ids(u)]
    vents = [v for v in db.q("SELECT * FROM ventures ORDER BY name") if perms.can_view_venture(u, v)]
    dhid = "<input type=hidden name=d value=" + esc(req.query["d"]) + ">" if req.query.get("d") else ""
    filt = (f'<form class="filters" method="get">{dhid}'
            f'<select name="dept" data-autosubmit>{ui.options(vis, dept, empty=t(req, "common.all_departments"))}</select>'
            f'<select name="venture" data-autosubmit>{ui.options(vents, venture, empty=t(req, "common.all_ventures"))}</select>'
            + ("" if _giver_only(u) else f'<label class="chk"><input type="checkbox" name="mine" value="1" {"checked" if mine else ""} data-autosubmit> {esc(t(req, "task.only_mine"))}</label>')
            + f'<label class="chk"><input type="checkbox" name="given" value="1" {"checked" if given else ""} data-autosubmit> {esc(t(req, "task.given_by_me"))}</label></form>')
    act = f'<a class="btn" href="{esc(link(req, "/tasks/new"))}">+ {esc(t(req, "task.new"))}</a>'
    hint = f'<p class="muted small">{esc(t(req, "task.drag_hint"))}</p>'
    kanban = (f'<div class="kanban" data-statusboard data-csrf="{esc(req.session["csrf"])}" '
              f'data-move="{esc(link(req, "/tasks/0/status"))}">{"".join(cols)}</div>')
    return ui.layout(req, t(req, "nav.tasks"), task_tabs(req, "/tasks/all") + filt + hint + kanban, act)


@route("/tasks/archive")
def tasks_archive(req):
    """Arxiv: qayerdan (loyiha va ustun), kim va qachon arxivlagani; qaytarish yoki butunlay o'chirish."""
    from .views_boards import task_actions
    u = req.user
    board = safe_int(req.query.get("board"))
    where, args = ["t.archived_at IS NOT NULL"], []
    if req.query.get("board") == "none":
        where.append("t.board_id IS NULL")
    elif board:
        where.append("t.board_id=?"); args.append(board)
    rows = db.q(f"""SELECT t.*, d.name dname, d.color, a.full_name aname, b.full_name bname, bo.name boname, c.title ctitle
                    FROM tasks t JOIN departments d ON d.id=t.department_id LEFT JOIN users a ON a.id=t.assignee_id
                    LEFT JOIN users b ON b.id=t.archived_by LEFT JOIN boards bo ON bo.id=t.board_id
                    LEFT JOIN board_columns c ON c.id=t.column_id
                    WHERE {" AND ".join(where)} ORDER BY t.archived_at DESC LIMIT 500""", args)
    rows = [r for r in rows if perms.can_view_task(u, r)]

    def source(r):
        if r["board_id"] and r["boname"]:
            col = r["ctitle"] or (r["archived_from"].split(" › ", 1)[1] if " › " in (r["archived_from"] or "") else "")
            return (f'<a href="{esc(link(req, "/boards/%d" % r["board_id"]))}">{esc(r["boname"])}</a>'
                    + (f'<br><small class="muted">{esc(t(req, "task.column"))}: {esc(col)}</small>' if col else ""))
        if r["archived_from"]:                       # loyiha keyin o'chirilgan bo'lsa - arxivlash vaqtidagi nomi
            return f'{esc(r["archived_from"])}<br><small class="muted">{esc(t(req, "task.board_deleted"))}</small>'
        return f'{esc(t(req, "board.tab_all"))}<br><small class="muted">{esc(t(req, "task." + r["status"]))}</small>'

    table = ui.table(
        [t(req, "task.title"), t(req, "task.archived_source"), t(req, "common.department"), t(req, "task.archived_when"), ""],
        [[f'<a href="{esc(link(req, "/tasks/%d" % r["id"]))}">{esc(r["title"])}</a>'
          + (f'<br><small class="muted">{esc(r["aname"])}</small>' if r["aname"] else ""),
          source(r),
          ui.dept_chip({"name": r["dname"], "color": r["color"]}),
          esc((r["archived_at"] or "")[:16]) + (f'<br><small class="muted">{esc(r["bname"])}</small>' if r["bname"] else ""),
          f'<div class="arch-acts">{task_actions(req, r, "/tasks/archive")}</div>' if perms.can_edit_task(u, r) else ""]
         for r in rows]) if rows else ui.empty(req, "task.archive_empty")
    boards = db.q("""SELECT DISTINCT bo.id, bo.name FROM tasks t JOIN boards bo ON bo.id=t.board_id
                     WHERE t.archived_at IS NOT NULL ORDER BY bo.name""")
    opts = [("", t(req, "task.all_sources")), ("none", t(req, "board.tab_all"))] + [(str(x["id"]), x["name"]) for x in boards]
    filt = (f'<form class="filters" method="get"><select name="board" data-autosubmit aria-label="{esc(t(req, "task.archived_source"))}">'
            f'{ui.opt_list(opts, req.query.get("board", ""))}</select></form>')
    lead = f'<p class="muted">{esc(t(req, "task.archive_lead"))}</p>'
    return ui.layout(req, t(req, "nav.archive"), lead + filt + ui.card("", table, ""))


@route("/tasks/new", methods=("GET", "POST"))
@route(r"/tasks/(?P<tid>\d+)/edit", methods=("GET", "POST"))
def task_edit(req, tid=None):
    u = req.user
    task = db.row_dict(_get("tasks", int(tid))) if tid else None
    if task:
        require(perms.can_edit_task(u, task))
    from . import dept_cards
    sel = {task["department_id"]} if task else set()
    depts = [d for d in _my_depts(u) if not d["is_hidden"] or d["id"] in sel]
    depts.sort(key=dept_cards.sort_key)      # Messenger'dagidek ketma-ketlik
    require(bool(depts))
    err = ""
    vals = task or {"title": req.query.get("title", "")[:200], "description": req.query.get("desc", "")[:2000], "department_id": req.query.get("dept") or _default_dept(req),
                    "venture_id": req.query.get("venture"), "assignee_id": None if _giver_only(u) else u["id"], "status": "todo", "priority": "normal",
                    "due_date": "", "estimated_hours": 0, "visibility": "private" if req.query.get("mine") == "1" else "team"}
    goal_cur = req.query.get("goal", "") if not task else goals.value_of(task)
    done_means = (task or {}).get("done_means", "") if task else ""
    # Hajmni vazifa beruvchi qo'yadi, bajaruvchi emas (aks holda hamma o'z ishini "katta" deb belgilaydi)
    can_size = not task or task["creator_id"] == u["id"] or perms.can_review_task(u, task)
    size_cur = (task["size"] if task and task["size"] in TASK_SIZES else "M")
    on_board = bool(task and task["board_id"])
    if req.method == "POST":
        goal_cur, done_means = req.f("goal"), req.f("done_means").strip()[:1000]
        gvals, gok = goals.parse(u, goal_cur)
        vis = "private" if req.f("visibility") == "private" else "team"
        nv = {"title": req.f("title"), "description": req.f("description"), "department_id": req.fi("department"),
              "venture_id": req.fi("venture"), "assignee_id": req.fi("assignee"), "status": req.f("status") or "todo",
              "priority": req.f("priority"), "due_date": req.f("due") or None, "estimated_hours": req.ff("estimate", 0)}
        if vis == "private":                 # shaxsiy vazifa - faqat o'ziga, maqsadsiz ham bo'ladi
            nv["assignee_id"] = u["id"]
            nv["venture_id"] = None
        if task and task["board_id"]:  # doskadagi kartaning holati ustun orqali o'zgaradi
            nv["status"] = task["status"]
        notify = req.f("notify") if req.f("notify") in TASK_NOTIFY else "off"
        plan, ferr = files.validate_form(req)
        if not nv["title"] or not nv["department_id"] or nv["priority"] not in PRIOS or nv["status"] not in TASK_ST:
            err = t(req, "err.invalid")
        elif vis != "private" and (gvals is None or (not gok and not on_board)):
            # Har bir ish maqsadga bog'lanadi: o'rin north-star'i, bottleneck, mijoz yoki venture (shaxsiy vazifa - shart emas)
            err = t(req, "goal.err_required")
        elif nv["assignee_id"] and nv["assignee_id"] != u["id"] and (not nv["due_date"] or len(done_means) < 5):
            # Boshqa odamga berilgan vazifa: muddat va "bajarildi degani" majburiy
            err = t(req, "task.err_handoff")
        elif nv["due_date"] and not valid_date(nv["due_date"]):
            err = t(req, "err.date")
        elif notify != "off" and not nv["due_date"]:
            err = t(req, "task.err_notify_due")
        elif ferr:
            err = t(req, ferr)
        elif not (0 <= (nv["estimated_hours"] or 0) <= 1000):
            err = t(req, "err.invalid")
        elif not perms.can_create_task_in(u, nv["department_id"]):
            err = t(req, "err.403")
        elif nv["venture_id"] and nv["venture_id"] != (task["venture_id"] if task else None) and not _venture_ok(u, nv["venture_id"]):
            # Ko'rinmaydigan loyihani vazifaga biriktirib, uni ko'rish huquqini olishga yo'l qo'yilmaydi
            err = t(req, "err.403")
        elif nv["assignee_id"] and not db.q1("SELECT 1 FROM users WHERE id=? AND is_active=1", (nv["assignee_id"],)):
            err = t(req, "task.err_assignee_dept")
        elif nv["assignee_id"] and nv["assignee_id"] != u["id"] and not perms.can_assign_others(u, nv["department_id"]):
            err = t(req, "task.err_assign")
        elif nv["assignee_id"] and nv["assignee_id"] != u["id"] and nv["department_id"] not in perms.user_dept_ids(nv["assignee_id"]):
            # Boshqa odamga berilsa - u shu bo'lim a'zosi bo'lishi kerak; o'ziga bersa - shart emas
            err = t(req, "task.err_assignee_dept")
        else:
            now = db.now()
            if task:
                db.ex("""UPDATE tasks SET title=?, description=?, department_id=?, venture_id=?, assignee_id=?, status=?, priority=?,
                         due_date=?, estimated_hours=?, updated_at=? WHERE id=?""", (*nv.values(), now, task["id"]))
                if (task["due_date"] or None) != nv["due_date"]:
                    db.ex("UPDATE tasks SET escalation=0 WHERE id=?", (task["id"],))     # yangi muddat - zinapoya qaytadan
                db.audit(u["id"], "Task", task["id"], task, nv)
                tid = task["id"]
            else:
                tid = db.ex("""INSERT INTO tasks(title, description, department_id, venture_id, assignee_id, status, priority, due_date,
                               estimated_hours, creator_id, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                            (*nv.values(), u["id"], now, now))
                db.audit(u["id"], "Task", tid, None, nv)
            db.ex("UPDATE tasks SET notify=?, done_means=?, visibility=? WHERE id=?", (notify, done_means, vis, tid))
            if can_size and req.f("size") in TASK_SIZES:
                db.ex("UPDATE tasks SET size=? WHERE id=?", (req.f("size"), tid))
            if gok:
                venture = gvals["venture_id"] or nv["venture_id"]
                db.ex("UPDATE tasks SET seat_id=?, bottleneck_id=?, client_id=?, venture_id=? WHERE id=?",
                      (gvals["seat_id"], gvals["bottleneck_id"], gvals["client_id"], venture, tid))
            if req.form.get("remove_image") == "1":
                for a in files.listing("task", tid, "image"):
                    files.delete(a["token"])
            files.apply(plan, "task", tid, u["id"])
            if nv["assignee_id"] and nv["assignee_id"] != u["id"] and (not task or task["assignee_id"] != nv["assignee_id"]):
                db.notify(nv["assignee_id"], t(_lang(nv["assignee_id"]), "notif.task_assigned", title=nv["title"], name=u["full_name"]), f"/tasks/{tid}")
            if task and task["board_id"]:  # doskadan tahrirlangan karta - doskaga qaytadi
                raise Redirect(link(req, f"/boards/{task['board_id']}?ok=common.saved"))
            raise Redirect(link(req, f"/tasks/{tid}?ok=common.saved"))
        vals = {**vals, **nv, "notify": notify, "seat_id": req.fi("seat"), "visibility": vis}
    dept_ids = [d["id"] for d in depts]
    if perms.gives_tasks(u) or perms.head_dept_ids(u):
        people = db.q(f"""SELECT DISTINCT u.id, u.full_name || ' (' || d.name || ')' name FROM memberships m JOIN users u ON u.id=m.user_id
                         JOIN departments d ON d.id=m.department_id WHERE m.department_id IN ({",".join(str(i) for i in dept_ids) or "0"})
                         AND u.is_active=1 ORDER BY d.name, u.full_name""")
        if not perms.gives_tasks(u):
            heads = perms.head_dept_ids(u)
            allowed = {r["user_id"] for r in db.q(f"SELECT user_id FROM memberships WHERE department_id IN ({','.join(str(i) for i in heads) or '0'})")} | {u["id"]}
            people = [p for p in people if p["id"] in allowed]
    else:
        people = [{"id": u["id"], "name": u["full_name"]}]
    vents = [v for v in db.q("SELECT * FROM ventures WHERE status!='archived' ORDER BY name") if perms.can_view_venture(u, v)]
    notify_opts = ui.opt_list([(k, t(req, "task.notify." + k)) for k in TASK_NOTIFY], vals.get("notify") or "off")
    form = f"""<form method="post" class="card form" enctype="multipart/form-data">{ui.csrf_input(req)}
{f'<div class="flash err">{esc(err)}</div>' if err else ''}
{ui.field(t(req, "task.title"), f'<input name="title" required maxlength="200" value="{esc(vals["title"])}">')}
{ui.field(t(req, "common.description"), f'<textarea name="description" rows="4">{esc(vals["description"])}</textarea>')}
{ui.field(t(req, "task.done_means"), f'<textarea name="done_means" rows="2" maxlength="1000" placeholder="{esc(t(req, "task.done_means_ph"))}">{esc(done_means)}</textarea>', t(req, "task.done_means_hint"))}
{ui.field(t(req, "task.visibility"), f'<select name="visibility" data-vis>{ui.opt_list([("team", t(req, "task.vis_team")), ("private", t(req, "task.vis_private"))], vals.get("visibility") or "team")}</select>', t(req, "task.visibility_hint"))}
<div class="g3">
{ui.field(t(req, "common.department"), f'<select name="department" required>{ui.options(depts, vals["department_id"])}</select>')}
{ui.field(t(req, "common.venture"), f'<select name="venture">{ui.options(vents, vals["venture_id"], empty="—")}</select>')}
{ui.field(t(req, "goal.label") + ("" if on_board else " *"), goals.select(req, u, goal_cur, required=not on_board), t(req, "goal.hint_board" if on_board else "goal.hint"))}
{ui.field(t(req, "task.assignee"), f'<select name="assignee">{ui.options(people, vals["assignee_id"], empty="—")}</select>')}
{ui.field(t(req, "common.status"), f'<select name="status">{ui.opt_list([(s, t(req, "task." + s)) for s in TASK_ST], vals["status"])}</select>')}
{ui.field(t(req, "common.priority"), f'<select name="priority">{ui.opt_list([(p, t(req, "prio." + p)) for p in PRIOS], vals["priority"])}</select>')}
{ui.field(t(req, "common.due"), f'<input type="date" name="due" value="{esc(vals["due_date"] or "")}">')}
{ui.field(t(req, "task.size"), f'<select name="size"{"" if can_size else " disabled"}>{ui.opt_list([(k, t(req, "task.size." + k)) for k in TASK_SIZES], size_cur)}</select>', t(req, "task.size_hint"))}
{ui.field(t(req, "task.estimate"), f'<input type="number" name="estimate" min="0" step="0.5" value="{esc(vals["estimated_hours"] or 0)}">')}
{ui.field(t(req, "task.notify"), f'<select name="notify">{notify_opts}</select>', t(req, "task.notify_hint"))}
</div>
<div class="g2">{upload_fields(req, "task", task["id"] if task else None)}</div>
<button class="btn">{esc(t(req, "common.save"))}</button></form>"""
    return ui.layout(req, t(req, "task.edit") if task else t(req, "task.new"), form)


def _on_task(u, task):
    return u["id"] in (task["assignee_id"], task["creator_id"], task["reviewer_id"]) or perms.can_review_task(u, task)


def _checklist_card(req, u, task):
    """Vazifa ichidagi kichik qadamlar. Qoidasiz va bildirishnomasiz."""
    items = db.q("SELECT * FROM task_checklist WHERE task_id=? ORDER BY position, id", (task["id"],))
    can = _on_task(u, task) and not task["archived_at"]
    action = esc(link(req, f"/tasks/{task['id']}/checklist"))
    csrf = ui.csrf_input(req)
    rows = []
    for it in items:
        box = "☑" if it["done"] else "☐"
        if can:
            toggle = (f'<form method="post" action="{action}" class="ck-f">{csrf}<input type="hidden" name="item" value="{it["id"]}">'
                      f'<button class="ck-box{" on" if it["done"] else ""}" name="action" value="toggle" aria-label="{esc(t(req, "check.toggle"))}">{box}</button></form>')
            rm = (f'<form method="post" action="{action}" class="ck-f">{csrf}<input type="hidden" name="item" value="{it["id"]}">'
                  f'<button class="ck-rm" name="action" value="delete" aria-label="{esc(t(req, "common.delete"))}">✕</button></form>')
        else:
            toggle, rm = f'<span class="ck-box{" on" if it["done"] else ""}">{box}</span>', ""
        rows.append(f'<li class="{"done" if it["done"] else ""}">{toggle}<span class="ck-t">{esc(it["body"])}</span>{rm}</li>')
    done_n = sum(1 for it in items if it["done"])
    add = (f'<form method="post" action="{action}" class="ck-add">{csrf}<input type="hidden" name="action" value="add">'
           f'<input name="body" maxlength="200" required placeholder="{esc(t(req, "check.add_ph"))}">'
           f'<button class="btn sm">+ {esc(t(req, "check.add"))}</button></form>') if can else ""
    if not items and not can:
        return ""
    head = t(req, "check.title") + (f" · {done_n}/{len(items)}" if items else "")
    return ui.card(head, f'<ul class="checklist">{"".join(rows)}</ul>{add}')


@route(r"/tasks/(?P<tid>\d+)/checklist", methods=("POST",))
def task_checklist(req, tid):
    u = req.user
    task = _get("tasks", int(tid))
    require(perms.can_view_task(u, task) and _on_task(u, task) and not task["archived_at"])
    a = req.f("action")
    if a == "add":
        body = " ".join(req.f("body").split())[:200]
        if body and db.q1("SELECT COUNT(*) n FROM task_checklist WHERE task_id=?", (task["id"],))["n"] < 50:
            pos = db.q1("SELECT COALESCE(MAX(position), -1) + 1 p FROM task_checklist WHERE task_id=?", (task["id"],))["p"]
            db.ex("INSERT INTO task_checklist(task_id, body, position, created_by, created_at) VALUES (?,?,?,?,?)",
                  (task["id"], body, pos, u["id"], db.now()))
    elif a in ("toggle", "delete"):
        it = db.q1("SELECT * FROM task_checklist WHERE id=? AND task_id=?", (req.fi("item") or 0, task["id"]))
        if not it:
            raise HTTPError(404)
        if a == "delete":
            db.ex("DELETE FROM task_checklist WHERE id=?", (it["id"],))
        else:
            done = 0 if it["done"] else 1
            db.ex("UPDATE task_checklist SET done=?, done_by=?, done_at=? WHERE id=?",
                  (done, u["id"] if done else None, db.now() if done else None, it["id"]))
    else:
        raise HTTPError(400)
    raise Redirect(link(req, f"/tasks/{task['id']}"))


def _can_block(u, task):
    """Blok belgilash: vazifadagi har kim (ijrochi, bergan, tekshiruvchi) yoki tekshira oladigan rahbar."""
    return u["id"] in (task["assignee_id"], task["creator_id"], task["reviewer_id"]) or perms.can_review_task(u, task)


def _block_ui(req, u, task):
    csrf = ui.csrf_input(req)
    action = esc(link(req, f"/tasks/{task['id']}/block"))
    if task["blocked_at"]:
        who = db.q1("SELECT full_name FROM users WHERE id=?", (task["blocked_user_id"],)) if task["blocked_user_id"] else None
        by = task["blocked_by_text"] or (who["full_name"] if who else "")
        unb = (f'<form method="post" action="{action}">{csrf}<button class="btn ghost sm" name="action" value="unblock">'
               f'{esc(t(req, "block.unblock"))}</button></form>') if _can_block(u, task) else ""
        by_html = f'<p><b>{esc(t(req, "block.by"))}:</b> {esc(by)}</p>' if by else ""
        return (f'<div class="flash err blockbox" role="status"><b>⛔ {esc(t(req, "block.title"))}</b> · {esc(task["blocked_at"][:16])}'
                f'<p>{esc(task["blocked_reason"])}</p>{by_html}{unb}</div>')
    if not _can_block(u, task) or task["status"] == "done":
        return ""
    return (f'<details class="flowd"><summary>⛔ {esc(t(req, "block.mark"))}</summary>'
            f'<form method="post" action="{action}" class="flowf">{csrf}<input type="hidden" name="action" value="block">'
            f'<textarea name="reason" rows="2" required minlength="5" placeholder="{esc(t(req, "block.reason_ph"))}"></textarea>'
            f'<input name="by" maxlength="200" required placeholder="{esc(t(req, "block.by_ph"))}">'
            f'<button class="btn ghost danger sm">{esc(t(req, "block.mark"))}</button></form></details>')


@route(r"/tasks/(?P<tid>\d+)/block", methods=("POST",))
def task_block(req, tid):
    u = req.user
    task = _get("tasks", int(tid))
    require(perms.can_view_task(u, task) and _can_block(u, task) and not task["archived_at"])
    if req.f("action") == "block":
        reason, by = req.f("reason").strip()[:1000], req.f("by").strip()[:200]
        if len(reason) < 5 or not by:
            raise Redirect(link(req, f"/tasks/{task['id']}?err=block.err"))
        db.ex("UPDATE tasks SET blocked_at=?, blocked_reason=?, blocked_by_text=?, blocked_user_id=? WHERE id=?",
              (db.now(), reason, by, u["id"], task["id"]))
        taskflow.note("blocked", task["id"], u["id"], f"{reason} — {by}")
        for p in {task["assignee_id"], task["creator_id"], task["reviewer_id"]} - {u["id"], None}:
            db.notify(p, t(_lang(p), "notif.task_blocked", title=task["title"], name=u["full_name"]) + f"\n{reason}", f"/tasks/{task['id']}")
    elif req.f("action") == "unblock":
        db.ex("UPDATE tasks SET blocked_at=NULL, blocked_reason='', blocked_by_text='', blocked_user_id=NULL WHERE id=?", (task["id"],))
        taskflow.note("unblocked", task["id"], u["id"], "")
    else:
        raise HTTPError(400)
    db.audit(u["id"], "Task", task["id"], {"blocked_at": task["blocked_at"]}, {"action": req.f("action")})
    raise Redirect(link(req, f"/tasks/{task['id']}?ok=common.saved"))


def _status_step(req, u, task, st):
    """Doskasiz vazifa holati: taskflow qoidalari bilan."""
    hours, reason = taskflow.step_inputs(req)
    try:
        taskflow.check(req, u, task, taskflow.STATUS_TYPE[st], hours, reason)
    except taskflow.StepError as e:
        raise Redirect(link(req, f"/tasks/{task['id']}?err={e.key}"))
    if st == task["status"]:
        return
    taskflow.apply(u, task, taskflow.STATUS_TYPE[st], hours, reason)
    db.ex("UPDATE tasks SET status=?, updated_at=? WHERE id=?", (st, db.now(), task["id"]))
    db.audit(u["id"], "Task", task["id"], {"status": task["status"]}, {"status": st})
    if st in ("review", "done"):
        sync_request_done(u, task)
    for p in {task["assignee_id"], task["creator_id"], task["reviewer_id"]} - {u["id"], None}:
        db.notify(p, t(_lang(p), "notif.task_moved", name=u["full_name"], title=task["title"], col=t(_lang(p), "task." + st))
                  + (f"\n{reason}" if reason else ""), f"/tasks/{task['id']}")


def _flow_actions(req, u, task):
    """Ijrochi va tekshiruvchi uchun aniq tugmalar (mobil uchun ham qulay)."""
    if not perms.can_change_task_status(u, task):
        return ""
    csrf = ui.csrf_input(req)
    cur = taskflow.current_type(task)
    board = bool(task["board_id"])
    cols = db.q("SELECT * FROM board_columns WHERE board_id=? ORDER BY position, id", (task["board_id"],)) if board else []

    def target(typ):
        """(nom, qiymat, maydon) - doskada ustun, doskasizda holat."""
        if board:
            c = next((c for c in cols if c["type"] == typ), None)
            return (c["title"], c["id"], "column") if c else None
        st = {"acknowledged": "todo", "in_progress": "in_progress", "completed": "review", "in_review": "review",
              "approved": "done", "return_fixes": "in_progress"}.get(typ)     # doskasizda "tashlash" yo'q - arxivlanadi
        return (t(req, "flow.btn." + typ), st, "status") if st else None
    action = link(req, f"/tasks/{task['id']}/move") if board else link(req, f"/tasks/{task['id']}")
    back = '<input type="hidden" name="back" value="task">'
    out = []
    mine = task["assignee_id"] == u["id"]
    if mine:
        # Faqat keyingi bitta qadam: Qabul qildim -> Qilyapman -> Bajardim (telefonda chalkashmasin)
        if cur == "assigned" and not task["accepted_at"] and target("acknowledged") and board and task["creator_id"] != u["id"]:
            tg = target("acknowledged")
            out.append(f'<form method="post" action="{esc(action)}">{csrf}{back}<button class="btn big" name="{tg[2]}" value="{tg[1]}">✋ {esc(t(req, "flow.btn.acknowledged"))}</button></form>')
        elif cur in ("assigned", "acknowledged", "return_fixes") and target("in_progress"):
            tg = target("in_progress")
            out.append(f'<form method="post" action="{esc(action)}">{csrf}{back}<button class="btn big" name="{tg[2]}" value="{tg[1]}">▶ {esc(t(req, "flow.btn.in_progress"))}</button></form>')
        elif cur in taskflow.WORK_TYPES and (target("completed") or target("in_review")):
            tg = target("completed") or target("in_review")
            out.append(f'<form method="post" action="{esc(action)}" class="flowf">{csrf}{back}<input type="hidden" name="{tg[2]}" value="{tg[1]}">'
                       f'<label>{esc(t(req, "flow.hours_label"))}<input name="hours" type="number" min="0.25" max="200" step="0.25" required placeholder="2"></label>'
                       f'<button class="btn big">✅ {esc(t(req, "flow.btn.completed"))}</button></form>')
    if perms.can_review_task(u, task) and not (mine and task["creator_id"] != u["id"]):
        if cur in taskflow.DONE_TYPES or (cur != "approved" and task["creator_id"] == u["id"] and mine):
            tg = target("approved")
            if tg:
                out.append(f'<form method="post" action="{esc(action)}">{csrf}{back}<button class="btn big ok" name="{tg[2]}" value="{tg[1]}">✔ {esc(t(req, "flow.btn.approved"))}</button></form>')
        if cur in taskflow.DONE_TYPES:
            tg = target("return_fixes") or target("in_progress")
            if tg:
                out.append(f'<form method="post" action="{esc(action)}" class="flowf">{csrf}{back}<input type="hidden" name="{tg[2]}" value="{tg[1]}">'
                           f'<textarea name="reason" rows="2" required minlength="5" placeholder="{esc(t(req, "flow.need_reason_return_fixes"))}"></textarea>'
                           f'<button class="btn ghost">↩ {esc(t(req, "flow.btn.return_fixes"))}</button></form>')
        if cur not in ("dropped", "approved") and perms.can_drop_task(u, task):
            tg = target("dropped")
            if tg:
                out.append(f'<details class="flowd"><summary>{esc(t(req, "flow.btn.dropped"))}</summary>'
                           f'<form method="post" action="{esc(action)}" class="flowf">{csrf}{back}<input type="hidden" name="{tg[2]}" value="{tg[1]}">'
                           f'<textarea name="reason" rows="2" required minlength="5" placeholder="{esc(t(req, "flow.need_reason_dropped"))}"></textarea>'
                           f'<button class="btn ghost danger">{esc(t(req, "flow.btn.dropped"))}</button></form></details>')
    if not out:
        wait = "flow.wait_review" if mine and cur in taskflow.DONE_TYPES else ""
        return f'<p class="hint">{esc(t(req, wait))}</p>' if wait else ""
    return '<div class="flowacts">' + "".join(out) + "</div>"


def _notes_card(req, task):
    rows = db.q("""SELECT n.*, u.full_name FROM task_notes n LEFT JOIN users u ON u.id=n.author_id
                   WHERE n.task_id=? ORDER BY n.id""", (task["id"],))
    if not rows:
        return ""
    items = []
    for n in rows:
        what = t(req, "flow.note." + n["kind"], h=n["body"]) if n["kind"] == "submitted" else t(req, "flow.note." + n["kind"])
        body = f'<p>{esc(n["body"])}</p>' if n["body"] and n["kind"] != "submitted" else ""
        items.append(f'<div class="cm"><div class="av">{esc((n["full_name"] or "?")[:1])}</div><div><b>{esc(n["full_name"] or "—")}</b> '
                     f'<span class="muted">{esc(what)}</span> <small>{esc(n["created_at"][:16])}</small>{body}</div></div>')
    return ui.card(t(req, "flow.history"), "".join(items))


@route(r"/tasks/(?P<tid>\d+)", methods=("GET", "POST"))
def task_detail(req, tid):
    u = req.user
    task = _get("tasks", int(tid))
    require(perms.can_view_task(u, task))
    if req.method == "POST":
        st = req.f("status")
        require(st in TASK_ST and not task["board_id"] and not task["archived_at"] and perms.can_change_task_status(u, task))
        _status_step(req, u, task, st)
        raise Redirect(link(req, "/tasks/my?ok=common.saved" if req.f("back") == "my" else f"/tasks/{task['id']}?ok=common.saved"))
    logs = db.q("SELECT l.*, u.full_name FROM timelogs l JOIN users u ON u.id=l.user_id WHERE task_id=? ORDER BY work_date DESC", (task["id"],))
    logs = [l for l in logs if perms.can_view_timelog(u, l)]
    spent = sum(l["hours"] for l in logs)
    v = db.q1("SELECT * FROM ventures WHERE id=?", (task["venture_id"],)) if task["venture_id"] else None
    seat = db.q1("SELECT id, name FROM seats WHERE id=?", (task["seat_id"],)) if task["seat_id"] else None
    info = [[esc(t(req, "common.department")), ui.dept_chip_by_id(task["department_id"])],
            [esc(t(req, "task.seat")), f'<a href="{esc(link(req, "/org/seats/%d" % seat["id"]))}">{esc(seat["name"])}</a>' if seat else "—"],
            [esc(t(req, "task.assignee")), esc(_user_name(task["assignee_id"]))],
            [esc(t(req, "task.creator")), esc(_user_name(task["creator_id"]))],
            [esc(t(req, "common.venture")), f'<a href="{esc(link(req, "/ventures/%d" % v["id"]))}">{esc(v["name"])}</a>' if v else "—"],
            [esc(t(req, "common.priority")), ui.prio_badge(req, task["priority"])],
            [esc(t(req, "common.due")), ui.due(req, task["due_date"], task["status"] == "done")],
            [esc(t(req, "task.estimate")), f'{hours(task["estimated_hours"])} / {esc(t(req, "task.spent"))}: {hours(spent)}']]
    if task["board_id"]:
        b = db.q1("SELECT name FROM boards WHERE id=?", (task["board_id"],))
        info.append([esc(t(req, "board.board")), f'<a href="{esc(link(req, "/boards/%d" % task["board_id"]))}">{esc(b["name"] if b else "—")}</a>'])
    if task["request_id"]:
        info.append([esc(t(req, "req.request")), f'<a href="{esc(link(req, "/requests/%d" % task["request_id"]))}">{esc(t(req, "req.open_request"))}</a>'])
    st_form = "" if task["archived_at"] else _flow_actions(req, u, task) + _block_ui(req, u, task)
    goal_row = task if goals.value_of(task) else (db.q1("SELECT * FROM boards WHERE id=?", (task["board_id"],)) if task["board_id"] else None)
    info.insert(1, [esc(t(req, "goal.label")), goals.html(req, goal_row) if goal_row else f'<span class="muted">{esc(t(req, "goal.none"))}</span>'])
    if task["done_means"]:
        info.insert(2, [esc(t(req, "task.done_means")), esc(task["done_means"])])
    if task["reviewer_id"]:
        info.insert(4, [esc(t(req, "flow.reviewer")), esc(_user_name(task["reviewer_id"]))])
    mins, finished = taskflow.duration(task)
    if task["accepted_at"]:
        info.append([esc(t(req, "flow.accepted_at")), esc(task["accepted_at"][:16])])
    if task["completed_at"]:
        info.append([esc(t(req, "flow.completed_at")), esc(task["completed_at"][:16])])
    if mins is not None:
        info.append([esc(t(req, "flow.dur_title" if finished else "flow.dur_running")),
                     f'<b class="dur{" done" if finished else ""}">⏱ {esc(taskflow.fmt_duration(req, mins))}</b>'])
    att = attachments_html(req, "task", task["id"], perms.can_edit_task(u, task))
    if perms.can_see_costs(u, task["department_id"]):
        cost = db.q1("SELECT COALESCE(SUM(cost),0) c FROM timelogs WHERE task_id=?", (task["id"],))["c"]
        info.append([esc(t(req, "task.cost")), esc(money(cost))])
    left = ui.card(t(req, "common.description"), f'<div class="desc">{esc(task["description"]) or "—"}</div>') + \
        _checklist_card(req, u, task) + (ui.card(t(req, "file.files"), att) if att else "") + _notes_card(req, task)
    if task["notify"] != "off" and task["due_date"]:
        info.append([esc(t(req, "task.notify")), "🔔 " + esc(t(req, "task.notify." + task["notify"]))])
    right = ui.card(t(req, "common.status"), ui.status_badge(req, "task", task["status"]) + _stepper(req, task) + st_form,
                    cls="flowcard") + ui.card(t(req, "req.details"), ui.table(["", ""], info, "kv"))
    act = ""
    if perms.can_edit_task(u, task):
        from .views_boards import task_actions
        act = (f'<a class="btn ghost" href="{esc(link(req, "/tasks/%d/edit" % task["id"]))}">{esc(t(req, "common.edit"))}</a>'
               f'<div class="task-acts">{task_actions(req, task)}</div>')
    banner = (f'<div class="flash warn">{esc(t(req, "task.is_archived", date=(task["archived_at"] or "")[:10]))}'
              f'{(" " + esc(t(req, "task.archived_from_text", src=task["archived_from"]))) if task["archived_from"] else ""}'
              f' <a href="{esc(link(req, "/tasks/archive"))}">{esc(t(req, "nav.archive"))} →</a></div>'
              if task["archived_at"] else "")
    return ui.layout(req, task["title"], banner + f'<div class="cols tcols"><div class="tmain">{left}</div><div class="tside">{right}</div></div>', act)


STEPS = ("assigned", "acknowledged", "in_progress", "in_review", "approved")


def _stepper(req, task):
    """Vazifa qayerda turibdi: Berildi -> Qabul -> Jarayonda -> Tekshiruvda -> Tasdiqlandi."""
    cur = taskflow.current_type(task)
    pos = {"assigned": 0, "acknowledged": 1, "in_progress": 2, "return_fixes": 2, "completed": 3, "in_review": 3, "approved": 4}.get(cur)
    if pos is None:            # tashlangan
        return ""
    items = []
    for i, k in enumerate(STEPS):
        cls = "done" if i < pos else ("now" if i == pos else "")
        if i == pos and cur == "return_fixes":
            cls += " back"
        items.append(f'<li class="{cls}"><i>{"✓" if i < pos else i + 1}</i><span>{esc(t(req, "step." + k))}</span></li>')
    return f'<ol class="stepper">{"".join(items)}</ol>'



# =====================================================================
#  LOYIHALAR (VENTURE)
# =====================================================================
def _venture_costs(u, vid):
    scope = perms.venture_cost_scope(u)
    rows = db.q(f"""SELECT d.id, d.name, d.color, COALESCE(SUM(l.hours),0) h, COALESCE(SUM({db.LOG_COST}),0) c FROM timelogs l
                   JOIN departments d ON d.id=l.department_id WHERE l.venture_id=? GROUP BY d.id ORDER BY c DESC""", (vid,))
    if scope is not None:
        rows = [r for r in rows if r["id"] in scope]
    return rows, scope


@route("/ventures")
def ventures(req):
    u = req.user
    rows = db.q("""SELECT v.*, d.name dname, d.color,
                   (SELECT COUNT(*) FROM tasks t WHERE t.venture_id=v.id AND t.status!='done' AND t.archived_at IS NULL) open_tasks,
                   (SELECT COALESCE(SUM(hours),0) FROM timelogs l WHERE l.venture_id=v.id) h
                   FROM ventures v LEFT JOIN departments d ON d.id=v.lead_department_id ORDER BY v.status, v.name""")
    rows = [v for v in rows if perms.can_view_venture(u, v)]
    cards = ""
    for v in rows:
        costs, scope = _venture_costs(u, v["id"])
        spent = sum(c["c"] for c in costs)
        money_line = ""
        if scope is None:
            pct = min(100, round(spent / v["budget"] * 100)) if v["budget"] else 0
            money_line = (f'<div class="bar"><i style="width:{pct}%"></i></div><small>{money(spent)} / {money(v["budget"])} ({pct}%)</small>')
        elif scope:
            money_line = f'<small>{esc(t(req, "venture.my_dept_cost"))}: {money(spent)}</small>'
        _ls = venture_logo_src(v)
        logo = f'<img src="{esc(_ls)}" alt="">' if _ls else f'<b>{esc(v["name"])}</b>'
        cards += (f'<a class="vcard" href="{esc(link(req, "/ventures/%d" % v["id"]))}"><div class="vl">{logo}</div>'
                  f'<div><b>{esc(v["name"])}</b> <span class="badge vc-{esc(v["venture_class"])}">{esc(t(req, "vclass." + v["venture_class"]))}</span> {ui.status_badge(req, "venture", v["status"])}<p>{esc(v["description"][:140])}</p>'
                  f'<small>{esc(t(req, "venture.lead"))}: {esc(v["dname"] or "—")} · {v["open_tasks"]} {esc(t(req, "dept.open_tasks_n"))} · {hours(v["h"])} {esc(t(req, "time.hours_short"))}</small>'
                  f'{money_line}</div></a>')
    act = f'<a class="btn" href="/ventures/new">+ {esc(t(req, "venture.new"))}</a>' if perms.can_manage_ventures(u) else ""
    return ui.layout(req, t(req, "nav.ventures"), f'<div class="vgrid">{cards}</div>' if cards else ui.empty(req), act)


VCLASSES = ("core", "showcase", "pause", "handed_over")
REVIEW_RESULTS = ("keep", "core", "showcase", "pause", "handover")


@route(r"/ventures/(?P<vid>\d+)/review", methods=("POST",))
def venture_review(req, vid):
    """Choraklik venture ko'rigi (Asoschi): natija va izoh; sinf natijaga qarab o'zgaradi."""
    u = req.user
    require(perms_v2.can_set_venture_class(u))
    v = _get("ventures", int(vid))
    result = req.f("result")
    if result not in REVIEW_RESULTS:
        raise Redirect(link(req, f"/ventures/{v['id']}?err=err.invalid"))
    new_cls = {"core": "core", "showcase": "showcase", "pause": "pause", "handover": "handed_over"}.get(result, v["venture_class"])
    if new_cls == "core" and v["venture_class"] != "core" and \
            db.q1("SELECT COUNT(*) c FROM ventures WHERE venture_class='core' AND id!=?", (v["id"],))["c"] >= 3:
        raise Redirect(link(req, f"/ventures/{v['id']}?err=venture.err_core_max"))
    db.ex("INSERT INTO venture_reviews(venture_id, reviewed_on, result, note, reviewed_by, created_at) VALUES (?,?,?,?,?,?)",
          (v["id"], db.today(), result, req.f("note")[:500], u["id"], db.now()))
    db.ex("UPDATE ventures SET venture_class=?, last_review=? WHERE id=?", (new_cls, db.today(), v["id"]))
    db.ex("INSERT INTO decisions(text, decided_by, decided_on, created_by, created_at) VALUES (?,?,?,?,?)",
          (f"Venture ko'rigi: {v['name']} - {result}", u["id"], db.today(), u["id"], db.now()))
    db.audit(u["id"], "Venture", v["id"], {"venture_class": v["venture_class"]}, {"venture_class": new_cls, "review": result})
    raise Redirect(link(req, f"/ventures/{v['id']}?ok=common.saved"))


VENTURE_MAX_MEMBERS = 5     # Har venturega eng ko'pi 5 ta jamoa a'zosi (menejerlar ham shu songa kiradi)


def venture_members(vid, managers_only=False):
    """Venture jamoasi (bo'limdan alohida): menejer(lar) avval, keyin a'zolar."""
    extra = " AND vm.is_manager=1" if managers_only else ""
    return db.q(f"""SELECT u.*, vm.is_manager FROM venture_members vm JOIN users u ON u.id=vm.user_id
                    WHERE vm.venture_id=?{extra} AND u.is_active=1 ORDER BY vm.is_manager DESC, u.full_name""", (int(vid),))


def venture_logo_src(v):
    """Venture logosi manzili: avval yuklangan logo (logo_file), keyin eski static logo."""
    keys = v.keys() if hasattr(v, "keys") else v
    if "logo_file" in keys and v["logo_file"]:
        return f'/ventures/{v["id"]}/logo'
    if "logo" in keys and v["logo"]:
        return f'/static/logos/{v["logo"]}'
    return ""


def dept_ventures(dept_id):
    """Shu bo'limga biriktirilgan (lead_department_id) faol venturelar."""
    return db.q("""SELECT * FROM ventures WHERE lead_department_id=? AND status IN ('planning','active','paused')
                   ORDER BY (status='active') DESC, name""", (int(dept_id),))


def _venture_team_card(req, u, v):
    mems = venture_members(v["id"])
    can = perms.can_manage_ventures(u)

    def _row(m):
        tag = f' <span class="badge">{esc(t(req, "venture.manager"))}</span>' if m["is_manager"] else ""
        rm = (f'<form method="post" action="{esc(link(req, "/ventures/%d/members/%d/remove" % (v["id"], m["id"])))}" class="inline-acts">'
              f'{ui.csrf_input(req)}<button class="btn sm ghost">{esc(t(req, "venture.remove_member"))}</button></form>') if can else ""
        return [f'<a href="{esc(link(req, "/users/%d" % m["id"]))}">{esc(m["full_name"])}</a>{tag}', esc(m["profession"] or "—"), rm]

    tbl = ui.table([t(req, "user.name"), t(req, "ppl.profession"), ""], [_row(m) for m in mems]) if mems else ui.empty(req)
    add = ""
    if can:
        if len(mems) >= VENTURE_MAX_MEMBERS:
            add = f'<p class="muted">{esc(t(req, "venture.team_full", n=VENTURE_MAX_MEMBERS))}</p>'
        else:
            free = db.q("""SELECT id, full_name AS name FROM users WHERE is_active=1 AND role!='admin'
                           AND id NOT IN (SELECT user_id FROM venture_members WHERE venture_id=?) ORDER BY full_name""", (v["id"],))
            sel = '<select name="user">' + ui.options(free, None, empty="—") + '</select>'
            chk = f'<label class="chk"><input type="checkbox" name="is_manager" value="1"> {esc(t(req, "venture.as_manager"))}</label>'
            add = (f'<form method="post" action="{esc(link(req, "/ventures/%d/members" % v["id"]))}" class="form vmem-add">{ui.csrf_input(req)}'
                   f'<div class="g2">{ui.field(t(req, "venture.add_member"), sel)}{ui.field("", chk)}</div>'
                   f'<button class="btn sm">{esc(t(req, "venture.add_member"))}</button></form>')
    return ui.card(t(req, "venture.team") + f' · {len(mems)}/{VENTURE_MAX_MEMBERS}', tbl + add)


@route(r"/ventures/(?P<vid>\d+)/members", methods=("POST",))
def venture_member_add(req, vid):
    u = req.user
    v = _get("ventures", int(vid))
    require(perms.can_manage_ventures(u))
    uid = req.fi("user")
    is_mgr = 1 if req.form.get("is_manager") else 0
    if uid and db.q1("SELECT 1 FROM users WHERE id=? AND is_active=1 AND role!='admin'", (uid,)):
        already = db.q1("SELECT 1 FROM venture_members WHERE venture_id=? AND user_id=?", (v["id"], uid))
        n = db.q1("SELECT COUNT(*) c FROM venture_members WHERE venture_id=?", (v["id"],))["c"]
        if not already and n >= VENTURE_MAX_MEMBERS:       # eng ko'pi 5 ta a'zo
            raise Redirect(link(req, f"/ventures/{v['id']}?err=venture.err_max_members"))
        db.ex("INSERT OR IGNORE INTO venture_members(venture_id, user_id, is_manager, created_at) VALUES (?,?,?,?)",
              (v["id"], uid, is_mgr, db.now()))
        db.ex("UPDATE venture_members SET is_manager=? WHERE venture_id=? AND user_id=?", (is_mgr, v["id"], uid))
        db.audit(u["id"], "Venture", v["id"], None, {"member_add": uid, "manager": is_mgr})
    raise Redirect(link(req, f"/ventures/{v['id']}?ok=common.saved"))


@route(r"/ventures/(?P<vid>\d+)/members/(?P<mid>\d+)/remove", methods=("POST",))
def venture_member_remove(req, vid, mid):
    u = req.user
    v = _get("ventures", int(vid))
    require(perms.can_manage_ventures(u))
    db.ex("DELETE FROM venture_members WHERE venture_id=? AND user_id=?", (v["id"], int(mid)))
    db.audit(u["id"], "Venture", v["id"], {"member_remove": int(mid)}, None)
    raise Redirect(link(req, f"/ventures/{v['id']}?ok=common.saved"))


def _venture_links_html(req, v):
    """Instagram/Telegram/kanal/sayt havolalari - knopka bilan."""
    out = []
    for key, label, icon in (("instagram", "Instagram", "📷"), ("telegram", "Telegram", "✈"),
                             ("channel", t(req, "venture.channel"), "📣"), ("website", t(req, "venture.website"), "🌐")):
        url = (v[key] if key in v.keys() else "") or ""
        if url:
            href = url if url.startswith(("http://", "https://")) else "https://" + url
            out.append(f'<a class="btn ghost sm" href="{esc(href)}" target="_blank" rel="noopener noreferrer">{icon} {esc(label)}</a>')
    return f'<div class="v-links">{"".join(out)}</div>' if out else ""


def _venture_secrets_card(req, u, v):
    """Maxfiy ma'lumotlar (akkaunt/parol): faqat asoschi va venture menejerlariga, har ko'rish auditga yoziladi."""
    if not perms.can_view_venture_secret(u, v):
        return ""
    rows = db.q("SELECT * FROM venture_secrets WHERE venture_id=? ORDER BY label", (v["id"],))
    if rows:
        db.audit(u["id"], "VentureSecret", v["id"], None, {"event": "viewed", "count": len(rows)})
    can = perms.can_manage_ventures(u) or perms.can_view_venture_secret(u, v)
    items = ""
    for s in rows:
        urow = f'<div class="sec-row"><span class="sec-k">{esc(t(req, "sec.username"))}</span>' \
               f'<input readonly value="{esc(s["username"])}"><button type="button" class="btn sm ghost" data-copy>{esc(t(req, "sec.copy"))}</button></div>' if s["username"] else ""
        prow = f'<div class="sec-row"><span class="sec-k">{esc(t(req, "sec.secret"))}</span>' \
               f'<input readonly type="password" value="{esc(s["secret"])}"><button type="button" class="btn sm ghost" data-reveal>👁</button>' \
               f'<button type="button" class="btn sm ghost" data-copy>{esc(t(req, "sec.copy"))}</button></div>' if s["secret"] else ""
        urlrow = f'<div class="sec-row"><span class="sec-k">URL</span><a href="{esc(s["url"] if s["url"].startswith(("http://", "https://")) else "https://" + s["url"])}" target="_blank" rel="noopener noreferrer">{esc(s["url"])}</a></div>' if s["url"] else ""
        note = f'<p class="sec-note muted">{esc(s["note"])}</p>' if s["note"] else ""
        rm = (f'<form method="post" action="{esc(link(req, "/ventures/%d/secrets/%d/remove" % (v["id"], s["id"])))}" class="inline-acts">'
              f'{ui.csrf_input(req)}<button class="btn sm ghost">{esc(t(req, "common.delete"))}</button></form>') if can else ""
        items += f'<div class="sec-item"><div class="sec-h"><b>{esc(s["label"])}</b>{rm}</div>{urow}{prow}{urlrow}{note}</div>'
    add = ""
    if can:
        f_label = ui.field(t(req, "sec.label") + " *", '<input name="label" required maxlength="80" placeholder="Instagram / Bank / ...">')
        f_user = ui.field(t(req, "sec.username"), '<input name="username" maxlength="200">')
        f_secret = ui.field(t(req, "sec.secret"), '<input name="secret" maxlength="400">')
        f_url = ui.field("URL", '<input name="url" maxlength="300" placeholder="https://...">')
        f_note = ui.field(t(req, "tx.note"), '<input name="note" maxlength="400">')
        add = (f'<form method="post" action="{esc(link(req, "/ventures/%d/secrets" % v["id"]))}" class="form sec-add">{ui.csrf_input(req)}'
               f'<div class="g2">{f_label}{f_user}</div><div class="g2">{f_secret}{f_url}</div>{f_note}'
               f'<button class="btn sm">{esc(t(req, "sec.add"))}</button></form>')
    warn = f'<p class="muted small sec-warn">⚠ {esc(t(req, "sec.warn"))}</p>'
    return ui.card(t(req, "venture.secrets") + " 🔒", (items or f'<p class="muted">{esc(t(req, "sec.empty"))}</p>') + add + warn)


@route(r"/ventures/(?P<vid>\d+)/secrets", methods=("POST",))
def venture_secret_add(req, vid):
    u = req.user
    v = _get("ventures", int(vid))
    require(perms.can_view_venture_secret(u, v))
    label = req.f("label").strip()[:80]
    if label:
        now = db.now()
        db.ex("""INSERT INTO venture_secrets(venture_id, label, username, secret, url, note, created_by, created_at, updated_at)
                 VALUES (?,?,?,?,?,?,?,?,?)""",
              (v["id"], label, req.f("username").strip()[:200], req.f("secret").strip()[:400],
               req.f("url").strip()[:300], req.f("note").strip()[:400], u["id"], now, now))
        db.audit(u["id"], "VentureSecret", v["id"], None, {"event": "added", "label": label})   # parolning o'zi logga yozilmaydi
    raise Redirect(link(req, f"/ventures/{v['id']}?ok=common.saved#secrets"))


@route(r"/ventures/(?P<vid>\d+)/secrets/(?P<sid>\d+)/remove", methods=("POST",))
def venture_secret_remove(req, vid, sid):
    u = req.user
    v = _get("ventures", int(vid))
    require(perms.can_view_venture_secret(u, v))
    db.ex("DELETE FROM venture_secrets WHERE id=? AND venture_id=?", (int(sid), v["id"]))
    db.audit(u["id"], "VentureSecret", v["id"], {"event": "removed", "id": int(sid)}, None)
    raise Redirect(link(req, f"/ventures/{v['id']}?ok=common.deleted#secrets"))


@route(r"/ventures/(?P<vid>\d+)")
def venture_detail(req, vid):
    u = req.user
    v = _get("ventures", int(vid))
    require(perms.can_view_venture(u, v))
    costs, scope = _venture_costs(u, v["id"])
    body = ""
    stats = []
    if scope is None:
        spent = sum(c["c"] for c in costs)
        stats += [ui.stat(t(req, "venture.budget"), money(v["budget"])), ui.stat(t(req, "venture.spent"), money(spent)),
                  ui.stat(t(req, "venture.left"), money(v["budget"] - spent))]
    stats.append(ui.stat(t(req, "time.total_hours"), hours(db.q1("SELECT COALESCE(SUM(hours),0) h FROM timelogs WHERE venture_id=?", (v["id"],))["h"])))
    body += f'<div class="stats">{"".join(stats)}</div>'
    body += _venture_links_html(req, v)
    if scope is None or scope:
        mx = max([c["c"] for c in costs] + [1])
        bars = "".join(f'<div class="hb"><span>{ui.dept_chip(c)}</span><div><i style="width:{c["c"] / mx * 100:.0f}%;background:{esc(c["color"])}"></i></div>'
                       f'<b>{money(c["c"])}</b><small>{hours(c["h"])} {esc(t(req, "time.hours_short"))}</small></div>' for c in costs)
        note = "" if scope is None else f'<p class="muted">{esc(t(req, "venture.scope_note"))}</p>'
        body_cost = ui.card(t(req, "venture.cost_by_dept"), (bars or ui.empty(req)) + note)
    else:
        body_cost = ""
    tasks = [x for x in db.q("""SELECT t.*, d.name dname, d.color FROM tasks t JOIN departments d ON d.id=t.department_id
                                WHERE venture_id=? AND t.archived_at IS NULL ORDER BY t.status, t.id DESC""", (v["id"],)) if perms.can_view_task(u, x)]
    ttbl = ui.table([t(req, "task.title"), t(req, "common.department"), t(req, "common.status")],
                    [[f'<a href="{esc(link(req, "/tasks/%d" % x["id"]))}">{esc(x["title"])}</a>', ui.dept_chip({"name": x["dname"], "color": x["color"]}),
                      ui.status_badge(req, "task", x["status"])] for x in tasks])
    reqs = [x for x in db.q("SELECT * FROM requests WHERE venture_id=? ORDER BY id DESC", (v["id"],)) if perms.can_view_request(u, x)]
    rtbl = ui.table([t(req, "req.number"), t(req, "req.title"), t(req, "req.route"), t(req, "common.status")],
                    [[f'<code>{esc(x["number"])}</code>', f'<a href="{esc(link(req, "/requests/%d" % x["id"]))}">{esc(x["title"])}</a>',
                      f'{ui.dept_chip_by_id(x["from_department_id"])} → {ui.dept_chip_by_id(x["to_department_id"])}', ui.status_badge(req, "req", x["status"])] for x in reqs])
    money_in = {r["category"]: r["s"] for r in db.q("""SELECT category, COALESCE(SUM(amount),0) s FROM transactions
                                                        WHERE venture_id=? AND direction='in' AND status='posted' GROUP BY category""", (v["id"],))}
    grants, invest = money_in.pop("grant", 0), money_in.pop("investment", 0)
    money_in.pop("loan", None)
    rev = sum(money_in.values())
    lead_u = db.q1("SELECT full_name FROM users WHERE id=?", (v["lead_user_id"],)) if v["lead_user_id"] else None
    info = [[esc(t(req, "venture.class")), f'<span class="badge vc-{esc(v["venture_class"])}">{esc(t(req, "vclass." + v["venture_class"]))}</span>'],
            [esc(t(req, "venture.lead_user")), esc(lead_u["full_name"] if lead_u else "—")],
            [esc(t(req, "money.revenue")), money(rev)], [esc(t(req, "cat.grant")), money(grants)], [esc(t(req, "cat.investment")), money(invest)],
            [esc(t(req, "venture.m_share")), f'{v["m_share_pct"]:g}%'], [esc(t(req, "venture.last_review")), esc(v["last_review"] or "—")],
            [esc(t(req, "common.status")), ui.status_badge(req, "venture", v["status"])],
            [esc(t(req, "venture.lead")), ui.dept_chip_by_id(v["lead_department_id"])],
            [esc(t(req, "venture.period")), f'{esc(v["start_date"] or "—")} → {esc(v["end_date"] or "—")}']]
    left = ui.card(t(req, "common.description"), f'<div class="desc">{esc(v["description"]) or "—"}</div>') + \
        _venture_team_card(req, u, v) + \
        f'<div id="secrets">{_venture_secrets_card(req, u, v)}</div>' + \
        ui.card(t(req, "nav.tasks"), ttbl or ui.empty(req)) + ui.card(t(req, "nav.requests"), rtbl or ui.empty(req))
    revs = db.q("""SELECT r.*, x.full_name FROM venture_reviews r LEFT JOIN users x ON x.id=r.reviewed_by
                   WHERE r.venture_id=? ORDER BY r.reviewed_on DESC, r.id DESC LIMIT 8""", (v["id"],))
    rev_html = ui.table([t(req, "tx.date"), t(req, "venture.review_result"), t(req, "tx.note")],
                        [[esc(r["reviewed_on"]), esc(t(req, "vrev." + r["result"])), esc(r["note"])] for r in revs])
    if perms_v2.can_set_venture_class(u):
        opts = ui.opt_list([(x, t(req, "vrev." + x)) for x in REVIEW_RESULTS], "keep")
        rev_html += (f'<form method="post" action="{esc(link(req, "/ventures/%d/review" % v["id"]))}" class="form">{ui.csrf_input(req)}'
                     f'<div class="g2">{ui.field(t(req, "venture.review_result"), f"<select name=result>{opts}</select>")}'
                     f'{ui.field(t(req, "tx.note"), "<input name=note maxlength=500>")}</div>'
                     f'<button class="btn sm">{esc(t(req, "venture.review_save"))}</button></form>')
    right = ui.card(t(req, "req.details"), ui.table(["", ""], info, "kv")) + body_cost + ui.card(t(req, "venture.reviews"), rev_html or ui.empty(req))
    _ls = venture_logo_src(v)
    logo = f'<div class="vhero"><img src="{esc(_ls)}" alt=""></div>' if _ls else ""
    act = f'<a class="btn ghost" href="/ventures/{v["id"]}/edit">{esc(t(req, "common.edit"))}</a>' if perms.can_manage_ventures(u) else ""
    act += f' <a class="btn" href="{esc(link(req, "/requests/new?" + qs(venture=v["id"])))}">+ {esc(t(req, "req.new"))}</a>'
    return ui.layout(req, v["name"], logo + body + f'<div class="cols"><div>{left}</div><div>{right}</div></div>', act)


@route("/ventures/new", methods=("GET", "POST"))
@route(r"/ventures/(?P<vid>\d+)/edit", methods=("GET", "POST"))
def venture_edit(req, vid=None):
    require(perms.can_manage_ventures(req.user))
    v = db.row_dict(_get("ventures", int(vid))) if vid else None
    err = ""
    if req.method == "POST":
        data = {"name": req.f("name"), "code": req.f("code").lower(), "description": req.f("description"), "status": req.f("status"),
                "budget": max(0.0, req.ff("budget", 0)), "start_date": req.f("start") or None, "end_date": req.f("end") or None,
                "lead_department_id": req.fi("lead")}
        links = {"instagram": req.f("instagram").strip()[:200], "telegram": req.f("telegram").strip()[:200],
                 "channel": req.f("channel").strip()[:200], "website": req.f("website").strip()[:200]}
        vclass = req.f("vclass") if req.f("vclass") in VCLASSES else (v["venture_class"] if v else "showcase")
        if not perms_v2.can_set_venture_class(req.user):
            vclass = v["venture_class"] if v else "showcase"
        v2v = {"venture_class": vclass, "lead_user_id": req.fi("lead_user"), "m_share_pct": min(100.0, max(0.0, req.ff("m_share", 0)))}
        core_n = db.q1("SELECT COUNT(*) c FROM ventures WHERE venture_class='core' AND id!=?", (vid or 0,))["c"]
        logo_up = (req.files.get("logo_file") or [None])[0]
        logo_info, lerr = (None, None)
        if logo_up and logo_up.filename:
            logo_info, lerr = files.check(logo_up, True)
        else:
            logo_up = None
        if not data["name"] or not re.fullmatch(r"[a-z0-9_-]{2,30}", data["code"]) or data["status"] not in ("planning", "active", "paused", "archived"):
            err = t(req, "err.invalid")
        elif lerr:
            err = t(req, lerr)
        elif any(x and not valid_date(x) for x in (data["start_date"], data["end_date"])):
            err = t(req, "err.date")
        elif data["start_date"] and data["end_date"] and data["end_date"] < data["start_date"]:
            err = t(req, "err.date")
        elif db.q1("SELECT id FROM ventures WHERE code=? AND id!=?", (data["code"], vid or 0)):
            err = t(req, "dept.err_taken")
        elif v2v["venture_class"] == "core" and core_n >= 3:
            err = t(req, "venture.err_core_max")
        else:
            if v:
                db.ex("""UPDATE ventures SET name=?, code=?, description=?, status=?, budget=?, start_date=?, end_date=?,
                         lead_department_id=? WHERE id=?""", (*data.values(), v["id"]))
                db.audit(req.user["id"], "Venture", v["id"], v, data)
                vid = v["id"]
            else:
                vid = db.ex("""INSERT INTO ventures(name, code, description, status, budget, start_date, end_date, lead_department_id,
                               created_at) VALUES (?,?,?,?,?,?,?,?,?)""", (*data.values(), db.now()))
                db.audit(req.user["id"], "Venture", vid, None, data)
            db.ex("UPDATE ventures SET venture_class=?, lead_user_id=?, m_share_pct=? WHERE id=?", (*v2v.values(), vid))
            db.ex("UPDATE ventures SET instagram=?, telegram=?, channel=?, website=? WHERE id=?", (*links.values(), vid))
            if logo_up and logo_info:
                old = db.q1("SELECT logo_file FROM ventures WHERE id=?", (vid,))["logo_file"]
                db.ex("UPDATE ventures SET logo_file=?, logo_file_mime=? WHERE id=?",
                      (files.save_avatar(logo_up, logo_info, old), logo_info[1], vid))
            elif req.form.get("remove_logo") == "1":
                files.remove_file(db.q1("SELECT logo_file FROM ventures WHERE id=?", (vid,))["logo_file"])
                db.ex("UPDATE ventures SET logo_file='', logo_file_mime='' WHERE id=?", (vid,))
            raise Redirect(f"/ventures/{vid}?ok=common.saved")
        v = {**(v or {}), **data, **v2v, **links}
    v = v or {"name": "", "code": "", "description": "", "status": "active", "budget": 0, "start_date": "", "end_date": "",
              "lead_department_id": None, "instagram": "", "telegram": "", "channel": "", "website": ""}
    depts = db.q("SELECT * FROM departments WHERE is_active=1 AND COALESCE(is_hidden,0)=0 ORDER BY name")
    cur_logo = ""
    if v.get("id") and v.get("logo_file"):
        cur_logo = (f'<div class="pf-cur"><a href="/ventures/{int(v["id"])}/logo" target="_blank" rel="noopener">🖼 {esc(t(req, "venture.logo_view"))}</a>'
                    f'<label class="chk"><input type="checkbox" name="remove_logo" value="1"> {esc(t(req, "file.remove"))}</label></div>')
    logo_field = (cur_logo + f'<label class="btn ghost sm pf-up">📎 {esc(t(req, "venture.logo_pick"))}'
                  f'<input type="file" name="logo_file" accept="{files.ACCEPT_IMAGE}" hidden data-fname></label>')
    form = f"""<form method="post" class="card form" enctype="multipart/form-data">{ui.csrf_input(req)}
{f'<div class="flash err">{esc(err)}</div>' if err else ''}
<div class="g2">
{ui.field(t(req, "common.name"), f'<input name="name" required value="{esc(v["name"])}">')}
{ui.field(t(req, "dept.code"), f'<input name="code" required pattern="[a-z0-9_-]{{2,30}}" value="{esc(v["code"])}">')}
{ui.field(t(req, "common.status"), f'<select name="status">{ui.opt_list([(s, t(req, "venture." + s)) for s in ("planning", "active", "paused", "archived")], v["status"])}</select>')}
{ui.field(t(req, "venture.lead"), f'<select name="lead">{ui.options(depts, v["lead_department_id"], empty="—")}</select>', t(req, "venture.lead_hint"))}
{ui.field(t(req, "venture.budget"), f'<input name="budget" type="number" min="0" step="100000" value="{esc(int(v["budget"] or 0))}">')}
{ui.field(t(req, "venture.class"), f'<select name="vclass"{"" if perms_v2.can_set_venture_class(req.user) else " disabled"}>{ui.opt_list([(c, t(req, "vclass." + c)) for c in VCLASSES], v.get("venture_class") or "showcase")}</select>', t(req, "venture.class_hint"))}
{ui.field(t(req, "venture.lead_user"), f'<select name="lead_user">{ui.options(db.q("SELECT id, full_name AS name FROM users WHERE is_active=1 AND role!=? ORDER BY full_name", ("admin",)), v.get("lead_user_id"), empty="—")}</select>')}
{ui.field(t(req, "venture.m_share"), f'<input name="m_share" type="number" min="0" max="100" step="0.5" value="{(v.get("m_share_pct") or 0):g}">')}
{ui.field(t(req, "venture.logo"), logo_field, t(req, "venture.logo_hint"))}
{ui.field(t(req, "venture.start"), f'<input type="date" name="start" value="{esc(v["start_date"] or "")}">')}
{ui.field(t(req, "venture.end"), f'<input type="date" name="end" value="{esc(v["end_date"] or "")}">')}
{ui.field("Instagram", f'<input name="instagram" value="{esc(v.get("instagram") or "")}" placeholder="https://instagram.com/...">')}
{ui.field("Telegram", f'<input name="telegram" value="{esc(v.get("telegram") or "")}" placeholder="https://t.me/...">')}
{ui.field(t(req, "venture.channel"), f'<input name="channel" value="{esc(v.get("channel") or "")}" placeholder="https://t.me/...">')}
{ui.field(t(req, "venture.website"), f'<input name="website" value="{esc(v.get("website") or "")}" placeholder="https://...">')}
</div>
{ui.field(t(req, "common.description"), f'<textarea name="description" rows="4">{esc(v["description"])}</textarea>')}
<button class="btn">{esc(t(req, "common.save"))}</button></form>"""
    return ui.layout(req, t(req, "venture.edit") if vid else t(req, "venture.new"), form)


# =====================================================================
#  HISOBOTLAR
# =====================================================================
@route("/reports")
def reports(req):
    u = req.user
    month = req.query.get("month") or db.today()[:7]
    if not re.fullmatch(r"\d{4}-\d{2}", month):
        month = db.today()[:7]
    scope = perms.venture_cost_scope(u)  # None=hammasi, set()=faqat o'zi
    body = f'<form class="filters" method="get"><input type="month" name="month" value="{esc(month)}" data-autosubmit></form>'
    if scope is not None and not scope:
        rows = db.q(f"""SELECT COALESCE(v.name,'—') vname, d.name dname, SUM(l.hours) h, SUM({db.LOG_COST}) c FROM timelogs l
                       JOIN departments d ON d.id=l.department_id LEFT JOIN ventures v ON v.id=l.venture_id
                       WHERE l.user_id=? AND substr(l.work_date,1,7)=? GROUP BY vname, dname ORDER BY h DESC""", (u["id"], month))
        body += f'<p class="lead">{esc(t(req, "rep.member_note"))}</p>'
        body += ui.card(t(req, "rep.my_hours"), ui.table([t(req, "common.venture"), t(req, "common.department"), t(req, "time.hours"), t(req, "time.cost")],
                        [[esc(r["vname"]), esc(r["dname"]), hours(r["h"]), money(r["c"])] for r in rows]) or ui.empty(req))
        return ui.layout(req, t(req, "nav.reports"), body)
    dfilter = "" if scope is None else f" AND l.department_id IN ({','.join(str(i) for i in scope)})"
    rows = db.q(f"""SELECT d.id did, d.name dname, d.color, COALESCE(v.name, ?) vname, SUM(l.hours) h, SUM({db.LOG_COST}) c
                    FROM timelogs l JOIN departments d ON d.id=l.department_id LEFT JOIN ventures v ON v.id=l.venture_id
                    WHERE substr(l.work_date,1,7)=?{dfilter} GROUP BY d.id, vname ORDER BY d.name, c DESC""", (t(req, "rep.no_venture"), month))
    people = db.q(f"""SELECT u.id, u.full_name, d.name dname, SUM(l.hours) h, SUM({db.LOG_COST}) c FROM timelogs l JOIN users u ON u.id=l.user_id
                      JOIN departments d ON d.id=l.department_id WHERE substr(l.work_date,1,7)=?{dfilter}
                      GROUP BY u.id, d.id ORDER BY h DESC""", (month,))
    if req.query.get("format") == "csv":
        out = [[r["dname"], r["vname"], "", r["h"], round(r["c"])] for r in rows]
        out += [[p["dname"], "", p["full_name"], p["h"], round(p["c"]) if perms.can_view_hourly_cost(u, p["id"]) else "—"] for p in people]
        return csv_response([t(req, "common.department"), t(req, "common.venture"), t(req, "user.name"), t(req, "time.hours"), t(req, "time.cost")],
                            out, f"hisobot-{month}.csv")
    tot_h = sum(r["h"] for r in rows)
    tot_c = sum(r["c"] for r in rows)
    body += f'<div class="stats">{ui.stat(t(req, "time.total_hours"), hours(tot_h))}{ui.stat(t(req, "time.total_cost"), money(tot_c))}</div>'
    if scope is not None:
        body += f'<p class="lead">{esc(t(req, "rep.head_note"))}</p>'
    body += ui.card(t(req, "rep.dept_venture"), ui.table(
        [t(req, "common.department"), t(req, "common.venture"), t(req, "time.hours"), t(req, "time.cost")],
        [[ui.dept_chip({"name": r["dname"], "color": r["color"]}), esc(r["vname"]), hours(r["h"]), money(r["c"])] for r in rows]) or ui.empty(req))
    body += ui.card(t(req, "rep.by_person"), ui.table(
        [t(req, "user.name"), t(req, "common.department"), t(req, "time.hours"), t(req, "time.cost")],
        [[esc(p["full_name"]), esc(p["dname"]), hours(p["h"]),
          money(p["c"]) if perms.can_view_hourly_cost(u, p["id"]) else '<span class="muted">🔒</span>'] for p in people]) or ui.empty(req))
    rq = db.q(f"""SELECT f.name fname, tt.name tname, COUNT(*) n, SUM(CASE WHEN r.status IN ('done','closed') THEN 1 ELSE 0 END) ok
                  FROM requests r JOIN departments f ON f.id=r.from_department_id JOIN departments tt ON tt.id=r.to_department_id
                  WHERE substr(r.created_at,1,7)=? {"" if scope is None else f"AND (r.from_department_id IN ({','.join(str(i) for i in scope)}) OR r.to_department_id IN ({','.join(str(i) for i in scope)}))"}
                  GROUP BY f.id, tt.id ORDER BY n DESC""", (month,))
    body += ui.card(t(req, "rep.requests_flow"), ui.table([t(req, "req.from"), t(req, "req.to"), t(req, "rep.count"), t(req, "rep.completed")],
                    [[esc(r["fname"]), esc(r["tname"]), r["n"], r["ok"]] for r in rq]) or ui.empty(req))
    if perms_v2.can_view_money(u):
        # v2: oylik P&L (birliklar va venturelar), ish haqi / daromad, moliya qoidalari
        from . import money as M
        from .views_money import rules_html
        mscope = perms_v2.money_scope(u)
        unit_names = None if mscope is None else {d["name"] for d in db.q("SELECT name, id FROM departments") if d["id"] in mscope}
        prow = [r for r in M.pnl(month) if unit_names is None or r[0] in unit_names]
        body += ui.card(t(req, "pnl.title", m=month), ui.table(
            [t(req, "pnl.unit"), t(req, "pnl.type"), t(req, "money.revenue"), t(req, "money.spend"), t(req, "pnl.result")],
            [[f'<span class="dchip" style="--c:{esc(c)}"><i></i>{esc(n)}</span>', esc(t(req, "unit." + ty)), money(i), money(o),
              f'<b class="{"pos" if i - o >= 0 else "neg"}">{money(i - o)}</b>'] for n, ty, pk, i, o, r, c in prow]) or ui.empty(req))
        if mscope is None:
            body += ui.card(t(req, "money.rules_title"), rules_html(req, month))
    act = f'<a class="btn ghost" href="{esc(link(req, "/reports?" + qs(month=month, format="csv")))}">⤓ {esc(t(req, "common.export"))}</a>'
    return ui.layout(req, t(req, "nav.reports"), body, act)


# =====================================================================
#  RUXSATLAR JADVALI
# =====================================================================
@route("/permissions")
def permissions_page(req):
    from .permission_matrix import MATRIX
    roles = ("admin", "executive", "head", "member")
    rows = [[f'<b>{esc(t(req, screen))}</b>'] + [esc(t(req, cells[r])) for r in roles] for screen, cells in MATRIX]
    tbl = ui.table([t(req, "perm.screen")] + [t(req, "role." + r) for r in roles], rows, "matrix")
    rules = "".join(f"<li>{esc(t(req, k))}</li>" for k in ("perm.rule1", "perm.rule2", "perm.rule3", "perm.rule4", "perm.rule5"))
    return ui.layout(req, t(req, "nav.permissions"), ui.card(t(req, "perm.key_rules"), f"<ul class='rules'>{rules}</ul>") + ui.card("", tbl))
