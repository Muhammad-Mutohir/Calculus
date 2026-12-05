"""Messenger v2: bo'limlararo so'rovlar - 4 bosqich, har doim bitta "kimda" (waiting_on), aniq o'tishlar, tarix.

Bosqichlar `requests.status` ustunida saqlanadi (boshqa modullar bilan moslik uchun):
    new          -> Yangi           (kutadi: qabul qiluvchi bo'lim boshlig'i)
    in_progress  -> Jarayonda       (kutadi: ijrochi)
    done         -> Tasdiq kutilmoqda (kutadi: so'rov yuboruvchi)
    closed / rejected / cancelled -> Yopilgan (natija: bajarildi / rad etildi / bekor qilindi)
Faqat TRANSITIONS dagi o'tishlar bor; boshqasi - HTTP 409.
"""
import json
from datetime import datetime, timedelta

from . import db, perms, ui
from .i18n import t
from .perms import require
from .web import HTTPError, Redirect, esc, link, qs

ACTIVE = ("new", "accepted", "in_progress", "done")
CLOSED = ("closed", "rejected", "cancelled")
STAGE = {"new": "new", "accepted": "new", "in_progress": "in_progress", "done": "to_confirm",
         "closed": "closed", "rejected": "closed", "cancelled": "closed"}
OUTCOME = {"closed": "completed", "rejected": "rejected", "cancelled": "cancelled"}
MIN_TITLE, MAX_TITLE, MIN_NEED, MIN_DONE, MIN_REASON = 15, 120, 20, 10, 10
MAX_URGENT = 2
MAX_SEND_BACKS = 3
VIEWS = ("todo", "sent", "dept", "all")


class Conflict(HTTPError):
    def __init__(self):
        super().__init__(409)


# ------------------------------------------------------------------ kim kim
def is_override(u):
    """Asoschi va COO istalgan o'tishni qila oladi (tarixda override deb yoziladi)."""
    return perms.is_founder(u) or perms.is_coo_any(u)


def sees_all(u):
    return perms.is_founder(u) or perms.sees_all(u) or perms.is_coo_any(u)


def my_depts(u):
    """Men boshlig'i/menejeri bo'lgan bo'limlar: is_head/'head' roli (eski usul) YOKI bo'limning
    bosh o'rnini (head_seat) egallagan bo'lsam (= bo'lim menejeri). Shu bilan rank IV menejer ham kiradi."""
    ids = set(perms.inbox_dept_ids(u))
    ids |= {r["id"] for r in db.q("""SELECT d.id FROM departments d JOIN seats s ON s.id=d.head_seat_id
                                     WHERE d.is_active=1 AND (s.owner_id=? OR s.backup_id=?)""", (u["id"], u["id"]))}
    return ids


def heads(dept_id):
    """Bo'lim mas'ullari (ariza shularga tushadi):
    1) bo'limning bosh o'rni (head_seat) egasi va zaxirasi - aniq belgilangan menejer;
    2) is_head belgilangan yoki 'head' rolli a'zolar (eski usul)."""
    ids = []
    d = db.q1("SELECT head_seat_id FROM departments WHERE id=?", (dept_id,))
    if d and d["head_seat_id"]:
        s = db.q1("SELECT owner_id, backup_id FROM seats WHERE id=?", (d["head_seat_id"],))
        if s:
            for uid in (s["owner_id"], s["backup_id"]):
                if uid and db.q1("SELECT 1 FROM users WHERE id=? AND is_active=1 AND role!='admin'", (uid,)):
                    ids.append(uid)
    for r in db.q("""SELECT x.id FROM memberships m JOIN users x ON x.id=m.user_id
                     WHERE m.department_id=? AND x.is_active=1 AND x.role!='admin' AND (m.is_head=1 OR x.role='head')
                     ORDER BY m.is_head DESC, m.id""", (dept_id,)):
        ids.append(r["id"])
    seen = set()
    return [i for i in ids if not (i in seen or seen.add(i))]


def coo_ids():
    """Taymer eskalatsiyasi uchun COO (asoschi taymerlardan xabar olmaydi)."""
    from . import perms_v2
    ids = [r["id"] for r in db.q("SELECT * FROM users WHERE is_active=1") if r["role"] == "executive" or perms_v2.is_coo(r)]
    fid = perms.founder_id()
    return [i for i in ids if i != fid]


def head_of(dept_id):
    h = heads(dept_id)
    if h:
        return h[0]
    c = coo_ids()
    if c:
        return c[0]
    return perms.founder_id()


def _approval_pending(r):
    if r["kind"] != "money" or not r["approval_id"]:
        return False
    a = db.q1("SELECT status FROM approvals WHERE id=?", (r["approval_id"],))
    return bool(a and a["status"] == "pending")


def waiting_on(r):
    st = r["status"]
    if st in ("new", "accepted"):
        if _approval_pending(r):
            return (coo_ids() or [perms.founder_id()])[0]
        if st == "accepted" and r["assignee_id"]:
            return r["assignee_id"]
        return head_of(r["to_department_id"])
    if st == "in_progress":
        return r["assignee_id"] or head_of(r["to_department_id"])
    if st == "done":
        return r["requester_id"]
    return None


def recompute(rid):
    r = db.q1("SELECT * FROM requests WHERE id=?", (rid,))
    if r:
        db.ex("UPDATE requests SET waiting_on_user_id=? WHERE id=?", (waiting_on(r), rid))


def event(rid, actor, typ, frm=None, to=None, **data):
    db.ex("INSERT INTO request_events(request_id, actor_id, type, from_stage, to_stage, data, created_at) VALUES (?,?,?,?,?,?,?)",
          (rid, actor, typ, frm, to, json.dumps(data, ensure_ascii=False), db.now()))


def _lang(uid):
    r = db.q1("SELECT lang FROM users WHERE id=?", (uid,))
    return (r["lang"] if r else None) or "uz"


def _dname(did):
    d = db.q1("SELECT name FROM departments WHERE id=?", (did,))
    return d["name"] if d else "—"


def notify(uids, key, r, actor_id=None):
    """Xabar: <harakat> · <raqam> <sarlavha> · <kimdan> → <kimga>"""
    frm, to = _dname(r["from_department_id"]), _dname(r["to_department_id"])
    for uid in {x for x in uids if x} - {actor_id}:
        lg = _lang(uid)
        db.notify(uid, f'{t(lg, key)} · {r["number"]} {r["title"]} · {frm} → {to}', f"/requests/{r['id']}")


# ------------------------------------------------------------------ ko'chirish (bir marta)
def migrate():
    """Eski 7 holatni 4 bosqichga ko'chiradi. Bir marta ('requests_v2'), eski jadval nusxasi saqlanadi."""
    db.ex("CREATE TABLE IF NOT EXISTS migrations (key TEXT PRIMARY KEY, applied_at TEXT NOT NULL)")
    if db.q1("SELECT 1 FROM migrations WHERE key='requests_v2'"):
        return False
    now = db.now()
    if not db.q1("SELECT 1 FROM sqlite_master WHERE name='requests_backup_v1'"):
        db.ex("CREATE TABLE requests_backup_v1 AS SELECT * FROM requests")
    for r in db.q("SELECT * FROM requests"):
        st, upd, note = r["status"], {}, {}
        if st == "accepted":
            if r["assignee_id"]:
                upd = {"status": "in_progress", "accepted_at": r["updated_at"]}
            else:
                upd = {"status": "new"}
                note["needs_assignee"] = True
        elif st == "in_progress":
            upd = {"accepted_at": r["updated_at"]} if r["assignee_id"] else {"status": "new"}
            if not r["assignee_id"]:
                note["needs_assignee"] = True
        elif st == "done":
            upd = {"done_at": now}                       # 72 soat ko'chirish vaqtidan hisoblanadi
        elif st in ("rejected", "cancelled"):
            if not (r["reject_reason"] or "").strip():
                upd = {"close_reason": "migrated"}
            else:
                upd = {"close_reason": r["reject_reason"]}
        if r["priority"] in ("high", "urgent"):
            upd.update({"urgent": 1, "urgent_reason": "migrated from High priority"})
        if r["due_date"] and not r["due_at"]:
            upd["due_at"] = r["due_date"][:10] + " 18:00"
        upd["stage_changed_at"] = r["updated_at"]
        db.ex("UPDATE requests SET " + ", ".join(f"{k}=?" for k in upd) + " WHERE id=?", (*upd.values(), r["id"]))
        recompute(r["id"])
        event(r["id"], None, "note", None, None, migrated=True, old_status=st, **note)
    db.ex("INSERT INTO migrations(key, applied_at) VALUES ('requests_v2', ?)", (now,))
    return True


# ------------------------------------------------------------------ o'tishlar
def can(u, r, action):
    """Kim qaysi harakatni qila oladi (5-bo'lim jadvali). (ruxsat, override)."""
    st = r["status"]
    mine_to = r["to_department_id"] in my_depts(u)
    head_from = r["from_department_id"] in my_depts(u)
    ok = False
    if action in ("assign", "reject"):
        ok = st in ("new", "accepted") and mine_to and not _approval_pending(r)
    elif action in ("reassign", "due"):
        ok = st == "in_progress" and mine_to
    elif action == "done":
        ok = st == "in_progress" and (r["assignee_id"] == u["id"] or mine_to)
    elif action in ("confirm", "sendback"):
        ok = st == "done" and r["requester_id"] == u["id"]
    elif action == "cancel":
        ok = st in ("new", "accepted", "in_progress") and (r["requester_id"] == u["id"] or head_from)
    if ok:
        return True, False
    if is_override(u) and _stage_allows(st, action) and not (action in ("assign", "reject") and _approval_pending(r)):
        return True, True
    return False, False


def _stage_allows(st, action):
    return {"assign": st in ("new", "accepted"), "reject": st in ("new", "accepted"), "reassign": st == "in_progress",
            "due": st == "in_progress", "done": st == "in_progress", "confirm": st == "done", "sendback": st == "done",
            "cancel": st in ("new", "accepted", "in_progress")}.get(action, False)


def _parse_due(v):
    v = (v or "").strip().replace("T", " ")[:16]
    try:
        return datetime.strptime(v, "%Y-%m-%d %H:%M")
    except ValueError:
        return None


def apply(u, r, action, form):
    """Bitta o'tish. Xato kiritishda ('err', kalit) qaytaradi; ruxsatsiz/noto'g'ri bosqichda 409."""
    ok, override = can(u, r, action)
    if not ok:
        raise Conflict()
    now, nowdt = db.now(), db.local_now()
    st0 = STAGE[r["status"]]
    upd, typ, data, notif = {}, action, {}, []
    if action == "assign":
        a = int(form.get("assignee") or 0) if str(form.get("assignee") or "").isdigit() else 0
        if not a or r["to_department_id"] not in perms.user_dept_ids(a) or not db.q1("SELECT 1 FROM users WHERE id=? AND is_active=1", (a,)):
            return "rq.err_assignee"
        nd = form.get("due")
        if nd:
            d = _parse_due(nd)
            if not d or d < nowdt + timedelta(hours=1):
                return "rq.err_due"
            if len((form.get("due_reason") or "").strip()) < MIN_REASON:
                return "rq.err_reason"
            upd.update({"due_at": d.strftime("%Y-%m-%d %H:%M"), "due_date": d.strftime("%Y-%m-%d")})
            data.update({"old_due": r["due_at"], "new_due": upd["due_at"], "reason": form.get("due_reason").strip()[:500]})
        upd.update({"status": "in_progress", "assignee_id": a, "accepted_at": now})
        typ, data["assignee"] = "assigned", a
        # Ijrochining Vazifalar bo'limida ham ko'rinsin: bog'liq vazifa
        tid = db.ex("""INSERT INTO tasks(title, description, department_id, venture_id, assignee_id, creator_id, reviewer_id, request_id, status,
                       priority, due_date, estimated_hours, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (f'[{r["number"]}] {r["title"]}', r["description"], r["to_department_id"], r["venture_id"], a,
                     u["id"], r["requester_id"], r["id"], "todo", "urgent" if r["urgent"] else "normal",
                     upd.get("due_date") or r["due_date"], 0, now, now))
        upd["task_id"] = tid
        notif = [([a], "rq.n_assigned"), ([r["requester_id"]], "rq.n_accepted")]
    elif action in ("reject", "cancel"):
        reason = (form.get("reason") or "").strip()
        if len(reason) < MIN_REASON:
            return "rq.err_reason"
        upd = {"status": "rejected" if action == "reject" else "cancelled", "close_reason": reason[:1000],
               "reject_reason": reason[:1000], "closed_at": now}
        typ = "rejected" if action == "reject" else "cancelled"
        data["reason"] = reason[:1000]
        notif = ([([r["requester_id"]], "rq.n_rejected")] if action == "reject"
                 else [(heads(r["to_department_id"]) + [r["assignee_id"]], "rq.n_cancelled")])
        if r["task_id"]:
            db.ex("UPDATE tasks SET status='done', updated_at=? WHERE id=? AND status!='done'", (now, r["task_id"]))
    elif action == "reassign":
        a = int(form.get("assignee") or 0) if str(form.get("assignee") or "").isdigit() else 0
        if not a or a == r["assignee_id"] or r["to_department_id"] not in perms.user_dept_ids(a) \
                or not db.q1("SELECT 1 FROM users WHERE id=? AND is_active=1", (a,)):
            return "rq.err_assignee"
        upd, typ = {"assignee_id": a}, "reassigned"
        data.update({"old": r["assignee_id"], "new": a})
        if r["task_id"]:
            db.ex("UPDATE tasks SET assignee_id=?, updated_at=? WHERE id=?", (a, now, r["task_id"]))
        notif = [([a, r["assignee_id"]], "rq.n_reassigned")]
    elif action == "due":
        d = _parse_due(form.get("due"))
        if not d or d < nowdt + timedelta(hours=1):
            return "rq.err_due"
        reason = (form.get("reason") or "").strip()
        if len(reason) < MIN_REASON:
            return "rq.err_reason"
        upd, typ = {"due_at": d.strftime("%Y-%m-%d %H:%M"), "due_date": d.strftime("%Y-%m-%d"), "escalation_level": 0}, "due_changed"
        data.update({"old_due": r["due_at"], "new_due": upd["due_at"], "reason": reason[:500]})
        if r["task_id"]:
            db.ex("UPDATE tasks SET due_date=?, updated_at=? WHERE id=?", (upd["due_date"], now, r["task_id"]))
        notif = [([r["requester_id"]], "rq.n_due")]
    elif action == "done":
        note = (form.get("note") or "").strip()
        if len(note) < MIN_REASON:
            return "rq.err_note"
        lnk = (form.get("link") or "").strip()[:500]
        upd = {"status": "done", "done_at": now, "result_note": (note + ("\n" + lnk if lnk else ""))[:3000]}
        typ = "marked_done"
        data.update({"note": note[:3000], "link": lnk})
        if r["task_id"]:
            db.ex("UPDATE tasks SET status='review', updated_at=? WHERE id=?", (now, r["task_id"]))
        notif = [([r["requester_id"]], "rq.n_done")]
    elif action == "confirm":
        upd, typ = {"status": "closed", "closed_at": now}, "confirmed"
        if r["task_id"]:
            db.ex("UPDATE tasks SET status='done', updated_at=? WHERE id=?", (now, r["task_id"]))
        notif = [([r["assignee_id"]], "rq.n_confirmed")]
    elif action == "sendback":
        reason = (form.get("reason") or "").strip()
        if len(reason) < MIN_REASON:
            return "rq.err_reason"
        data["reason"] = reason[:1000]
        if r["send_backs"] >= MAX_SEND_BACKS:
            # 4-qaytarish: qayta ochilmaydi, qabul qiluvchi bo'lim boshlig'iga eskalatsiya
            db.ex("UPDATE requests SET escalation_level=MAX(escalation_level,1), updated_at=? WHERE id=?", (now, r["id"]))
            event(r["id"], u["id"], "escalated", st0, st0, rule="send_back_4", override=override, **data)
            notify(heads(r["to_department_id"]) or [head_of(r["to_department_id"])], "rq.n_sendback_esc", r, u["id"])
            return None
        upd, typ = {"status": "in_progress", "send_backs": r["send_backs"] + 1, "done_at": None}, "sent_back"
        if r["task_id"]:
            db.ex("UPDATE tasks SET status='in_progress', updated_at=? WHERE id=?", (now, r["task_id"]))
        notif = [([r["assignee_id"]], "rq.n_sent_back")]
    else:
        raise Conflict()
    if "status" in upd:
        upd["stage_changed_at"] = now
    upd["updated_at"] = now
    db.ex("UPDATE requests SET " + ", ".join(f"{k}=?" for k in upd) + " WHERE id=?", (*upd.values(), r["id"]))
    recompute(r["id"])
    r2 = db.q1("SELECT * FROM requests WHERE id=?", (r["id"],))
    event(r["id"], u["id"], typ, st0, STAGE[r2["status"]], override=override, **data)
    db.audit(u["id"], "Request", r["id"], {"status": r["status"]}, {"status": r2["status"], "action": action})
    for uids, key in notif:
        notify(uids, key, r2, u["id"])
    return None


def after_approval(rid, ok):
    """Pul so'rovi tasdiqlandi -> Moliya boshlig'i tayinlaydi; rad etildi -> yopiladi."""
    r = db.q1("SELECT * FROM requests WHERE id=?", (rid,))
    if not r or r["status"] not in ("new", "accepted"):
        return
    now = db.now()
    if not ok:
        db.ex("UPDATE requests SET status='rejected', close_reason=?, closed_at=?, stage_changed_at=?, updated_at=? WHERE id=?",
              ("approval rejected", now, now, now, rid))
        event(rid, None, "rejected", "new", "closed", reason="approval rejected")
    recompute(rid)


# ------------------------------------------------------------------ ro'yxatlar
def _rows(where, args=()):
    return db.q(f"""SELECT r.*, fd.name fname, fd.color fcolor, td.name tname, td.color tcolor,
                    w.full_name wname, w.avatar wavatar, q.full_name qname, a.full_name aname
                    FROM requests r JOIN departments fd ON fd.id=r.from_department_id JOIN departments td ON td.id=r.to_department_id
                    LEFT JOIN users w ON w.id=r.waiting_on_user_id LEFT JOIN users q ON q.id=r.requester_id
                    LEFT JOIN users a ON a.id=r.assignee_id WHERE {where}""", args)


def _ids(s):
    return ",".join(str(int(i)) for i in s) or "0"


def todo_groups(u):
    md = _ids(my_depts(u))
    g = {"assign": [], "do": [], "confirm": []}
    for r in _rows(f"(r.status IN ('new','accepted') AND r.to_department_id IN ({md})) OR (r.status='in_progress' AND r.assignee_id=?) "
                   "OR (r.status='done' AND r.requester_id=?)", (u["id"], u["id"])):
        if r["status"] in ("new", "accepted"):
            if not _approval_pending(r):
                g["assign"].append(r)
        elif r["status"] == "in_progress":
            g["do"].append(r)
        else:
            g["confirm"].append(r)
    for k in g:
        g[k].sort(key=lambda r: (0 if r["urgent"] else 1, r["due_at"] or "9999"))
    return g


def todo_count(u):
    return sum(len(v) for v in todo_groups(u).values())


def dept_new_count(u):
    md = _ids(my_depts(u))
    return db.q1(f"SELECT COUNT(*) c FROM requests WHERE status IN ('new','accepted') AND to_department_id IN ({md})")["c"]


def can_view_dept(u):
    return bool(my_depts(u)) or sees_all(u)


def view_rows(u, view, state, q="", dept=None):
    if view == "sent":
        md = _ids(my_depts(u))
        rows = _rows(f"(r.requester_id=? OR r.from_department_id IN ({md}))", (u["id"],))
    elif view == "dept":
        md = _ids(my_depts(u)) if my_depts(u) else "0"
        rows = _rows(f"r.to_department_id IN ({md})")
    else:
        rows = _rows("1=1")
        if dept:
            rows = [r for r in rows if dept in (r["from_department_id"], r["to_department_id"])]
    if state == "closed":
        cutoff = (db.local_now() - timedelta(days=90)).strftime("%Y-%m-%d")
        rows = [r for r in rows if r["status"] in CLOSED and (r["closed_at"] or r["updated_at"] or "") >= cutoff]
        rows.sort(key=lambda r: r["closed_at"] or r["updated_at"] or "", reverse=True)
    else:
        rows = [r for r in rows if r["status"] in ACTIVE]
        now = db.local_now().strftime("%Y-%m-%d %H:%M")
        if view == "sent":
            order = {"done": 0, "new": 1, "accepted": 1, "in_progress": 2}
            rows.sort(key=lambda r: (order.get(r["status"], 3), r["due_at"] or "9999"))
        else:
            rows.sort(key=lambda r: (0 if r["urgent"] else 1, 0 if (r["due_at"] or "9999") < now else 1, r["due_at"] or "9999"))
    if q:
        ql = q.casefold()
        rows = [r for r in rows if any(ql in (x or "").casefold() for x in
                                       (r["number"], r["title"], r["fname"], r["tname"], r["qname"], r["aname"]))]
    return rows


# ------------------------------------------------------------------ ko'rinish
STAGE_CLS = {"new": "s-new", "in_progress": "s-prog", "to_confirm": "s-conf", "completed": "s-done", "rejected": "s-grey", "cancelled": "s-grey"}


def stage_pill(req, r):
    st = STAGE[r["status"]]
    key = OUTCOME[r["status"]] if st == "closed" else st
    label = t(req, ("outcome." if st == "closed" else "stage.") + key)
    return f'<span class="rq-pill {STAGE_CLS[key]}">{esc(label)}</span>'


def _dot(name, color):
    return f'<span class="rq-dep"><i style="background:{esc(color or "#888")}"></i>{esc(name)}</span>'


def _av(uid, name, avatar, size=22):
    from . import files
    if not uid:
        return ""
    if avatar and files.avatar_ok(avatar):
        return f'<img class="rq-av" src="/users/{uid}/avatar?v={esc(avatar[:8])}" alt="" width="{size}" height="{size}">'
    ini = "".join(p[:1] for p in (name or "?").split()[:2]).upper()
    return f'<span class="rq-av">{esc(ini)}</span>'


def due_text(req, r):
    if r["status"] in CLOSED:
        return f'<span class="muted">{esc((r["closed_at"] or "")[:10])}</span>'
    if not r["due_at"]:
        return '<span class="muted">—</span>'
    try:
        d = datetime.strptime(r["due_at"][:16], "%Y-%m-%d %H:%M")
    except ValueError:
        return esc(r["due_at"])
    now = db.local_now()
    if d < now:
        days = max(1, (now - d).days or 1) if (now - d) >= timedelta(hours=24) else 0
        lab = t(req, "rq.overdue_d", n=days) if days else t(req, "rq.overdue_h")
        return f'<span class="rq-late" title="{esc(r["due_at"])}">{esc(lab)}</span>'
    dd = (d.date() - now.date()).days
    lab = (t(req, "due.today") if dd == 0 else t(req, "rq.tomorrow") if dd == 1 else
           t(req, "rq.in_days", n=dd) if dd < 7 else d.strftime("%d.%m"))
    return f'<span title="{esc(r["due_at"])}">{esc(lab)}</span>'


def _href(req, **kw):
    keep = {k: req.query.get(k) for k in ("view", "state", "q", "dept") if req.query.get(k)}
    keep.update({k: v for k, v in kw.items()})
    keep = {k: v for k, v in keep.items() if v not in (None, "")}
    return link(req, "/requests" + ("?" + qs(**keep) if keep else ""))


def _members(dept_id):
    return db.q("""SELECT u.id, u.full_name name FROM memberships m JOIN users u ON u.id=m.user_id
                   WHERE m.department_id=? AND u.is_active=1 ORDER BY m.is_head DESC, u.full_name""", (dept_id,))


def _dt_default(hours=0):
    """Muddat uchun standart: hozir + 3 ish kuni, 18:00."""
    d, n = db.local_now(), 0
    while n < 3:
        d += timedelta(days=1)
        if d.weekday() < 5:
            n += 1
    return d.strftime("%Y-%m-%dT18:00")


def action_forms(req, u, r, compact=False):
    """Ruxsat etilgan harakatlar (server ham xuddi shu can() bilan tekshiradi)."""
    c = ui.csrf_input(req)
    base = esc(link(req, f"/requests/{r['id']}/action"))
    back = f'<input type="hidden" name="back" value="{esc(_href(req, open=r["id"] if req.query.get("open") else "", ok="", err="", hl="", sent=""))}">'
    out = []
    nowmin = db.local_now().strftime("%Y-%m-%dT%H:%M")

    def pop(label, cls, inner, action):
        return (f'<details class="rq-pop"><summary class="btn sm {cls}">{esc(label)}</summary><form method="post" action="{base}" class="rq-popf">'
                f'{c}{back}<input type="hidden" name="action" value="{action}">{inner}</form></details>')
    if can(u, r, "assign")[0]:
        opts = ui.options(_members(r["to_department_id"]), empty="—")
        inner = (f'<label>{esc(t(req, "rq.assignee"))}<select name="assignee" required>{opts}</select></label>'
                 f'<details class="rq-sub"><summary>{esc(t(req, "rq.change_due"))}</summary>'
                 f'<label>{esc(t(req, "rq.new_due"))}<input type="datetime-local" name="due" min="{nowmin}"></label>'
                 f'<label>{esc(t(req, "rq.reason"))}<input name="due_reason" minlength="{MIN_REASON}"></label></details>'
                 f'<button class="btn sm">{esc(t(req, "btn.accept_assign"))}</button>')
        out.append(pop(t(req, "btn.accept_assign"), "", inner, "assign"))
    if can(u, r, "reject")[0]:
        inner = (f'<label>{esc(t(req, "rq.reason"))}<textarea name="reason" rows="2" required minlength="{MIN_REASON}"></textarea></label>'
                 f'<button class="btn sm danger">{esc(t(req, "btn.reject"))}</button>')
        out.append(pop(t(req, "btn.reject"), "ghost", inner, "reject"))
    if can(u, r, "done")[0]:
        inner = (f'<label>{esc(t(req, "rq.result"))}<textarea name="note" rows="3" required minlength="{MIN_REASON}" '
                 f'placeholder="{esc(t(req, "rq.result_ph"))}"></textarea></label>'
                 f'<label>{esc(t(req, "rq.link"))}<input type="url" name="link" placeholder="https://"></label>'
                 f'<button class="btn sm">{esc(t(req, "btn.mark_done"))}</button>')
        out.append(pop(t(req, "btn.mark_done"), "", inner, "done"))
    if can(u, r, "confirm")[0]:
        out.append(f'<form method="post" action="{base}" class="rq-inl">{c}{back}<button class="btn sm" name="action" value="confirm">'
                   f'{esc(t(req, "btn.confirm"))}</button></form>')
    if can(u, r, "sendback")[0]:
        inner = (f'<label>{esc(t(req, "rq.reason"))}<textarea name="reason" rows="2" required minlength="{MIN_REASON}"></textarea></label>'
                 f'<button class="btn sm">{esc(t(req, "btn.send_back"))}</button>')
        out.append(pop(t(req, "btn.send_back"), "ghost", inner, "sendback"))
    if compact:
        return "".join(out)
    if can(u, r, "reassign")[0]:
        opts = ui.options([m for m in _members(r["to_department_id"]) if m["id"] != r["assignee_id"]], empty="—")
        inner = (f'<label>{esc(t(req, "rq.assignee"))}<select name="assignee" required>{opts}</select></label>'
                 f'<button class="btn sm">{esc(t(req, "rq.reassign"))}</button>')
        out.append(pop(t(req, "rq.reassign"), "ghost", inner, "reassign"))
    if can(u, r, "due")[0]:
        inner = (f'<label>{esc(t(req, "rq.new_due"))}<input type="datetime-local" name="due" required min="{nowmin}"></label>'
                 f'<label>{esc(t(req, "rq.reason"))}<input name="reason" required minlength="{MIN_REASON}"></label>'
                 f'<button class="btn sm">{esc(t(req, "common.save"))}</button>')
        out.append(pop(t(req, "rq.change_due"), "ghost", inner, "due"))
    if can(u, r, "cancel")[0]:
        inner = (f'<label>{esc(t(req, "rq.reason"))}<textarea name="reason" rows="2" required minlength="{MIN_REASON}"></textarea></label>'
                 f'<button class="btn sm danger">{esc(t(req, "btn.cancel"))}</button>')
        out.append(pop(t(req, "btn.cancel"), "ghost danger", inner, "cancel"))
    return "".join(out)


def row_menu(req, u, r):
    """Boshqa ko'rinishlarda ⋮: ochish + ruxsat etilgan harakatlar (tortmada) + nusxa/o'chirish."""
    from .views_work import _req_menu
    items = [f'<a href="{esc(_href(req, open=r["id"]))}">{esc(t(req, "fb.open"))}</a>']
    extra = _req_menu(req, u, r)
    m = extra.split('<div class="kmenu-pop">', 1)[1].rsplit("</div></details>", 1)[0] if extra else ""
    return (f'<details class="kmenu"><summary aria-label="{esc(t(req, "board.menu"))}">⋮</summary>'
            f'<div class="kmenu-pop">{"".join(items)}{m}</div></details>')


def table(req, u, rows, todo=False, hl=None):
    head = [t(req, "rq.col_no"), t(req, "rq.col_req"), t(req, "rq.col_route"), t(req, "col.waiting_on"), t(req, "common.due"),
            t(req, "common.status"), ""]
    out = []
    for r in rows:
        urg = f'<span class="rq-urg">{esc(t(req, "rq.urgent"))}</span>' if r["urgent"] and r["status"] in ACTIVE else ""
        who = ("—" if r["status"] in CLOSED else f'<span class="rq-who">{_av(r["waiting_on_user_id"], r["wname"], r["wavatar"])}'
               f'{esc(r["wname"] or "—")}</span>')
        act = f'<div class="rq-acts">{action_forms(req, u, r, compact=True)}</div>' if todo else row_menu(req, u, r)
        cls = ' class="rq-hl"' if hl and r["id"] == hl else ""
        out.append(f'<tr{cls}><td data-label="{esc(head[0])}"><a class="rq-no" href="{esc(_href(req, open=r["id"]))}">{esc(r["number"])}</a></td>'
                   f'<td data-label="{esc(head[1])}"><a class="rq-title" href="{esc(_href(req, open=r["id"]))}" title="{esc(r["title"])}">{urg}{esc(r["title"])}</a></td>'
                   f'<td data-label="{esc(head[2])}">{_dot(r["fname"], r["fcolor"])} → {_dot(r["tname"], r["tcolor"])}</td>'
                   f'<td data-label="{esc(head[3])}">{who}</td><td data-label="{esc(head[4])}">{due_text(req, r)}</td>'
                   f'<td data-label="{esc(head[5])}">{stage_pill(req, r)}</td><td class="rq-actc">{act}</td></tr>')
    if not out:
        return ""
    return ('<div class="rq-tablew"><table class="table mcards rq-table"><thead><tr>' + "".join(f"<th>{esc(h)}</th>" for h in head)
            + "</tr></thead><tbody>" + "".join(out) + "</tbody></table></div>")


def drawer(req, u, r):
    """O'ngdan ochiladigan panel: ro'yxat ko'rinib turadi."""
    ev = db.q("SELECT e.*, x.full_name FROM request_events e LEFT JOIN users x ON x.id=e.actor_id WHERE request_id=? ORDER BY e.id", (r["id"],))
    hist = []
    for e in ev:
        d = json.loads(e["data"] or "{}")
        if d.get("migrated"):
            txt = t(req, "rq.ev.migrated")
        else:
            txt = t(req, "rq.ev." + e["type"])
        extra = d.get("reason") or d.get("note") or ""
        if d.get("assignee"):
            extra = _user(d["assignee"])
        elif d.get("new") and e["type"] == "reassigned":
            extra = _user(d["new"])
        if d.get("new_due") and e["type"] in ("due_changed", "assigned"):
            extra = (extra + " · " if extra else "") + d["new_due"]
        ov = f' <span class="rq-ov">{esc(t(req, "rq.override"))}</span>' if d.get("override") else ""
        hist.append(f'<li><small>{esc(e["created_at"][:16])}</small><b>{esc(e["full_name"] or t(req, "rq.system"))}</b> · {esc(txt)}{ov}'
                    f'{f"<p>{esc(extra)}</p>" if extra else ""}</li>')
    comments = db.q("SELECT c.*, x.full_name FROM request_comments c JOIN users x ON x.id=c.author_id WHERE request_id=? ORDER BY c.id", (r["id"],))
    for cm in comments:
        hist.append(f'<li class="cm"><small>{esc(cm["created_at"][:16])}</small><b>{esc(cm["full_name"])}</b> · 💬<p>{esc(cm["body"])}</p></li>')
    kv = [(t(req, "rq.need"), esc(r["description"]) or "—"), (t(req, "rq.done_when"), esc(r["done_when"]) or "—")]
    if r["urgent"]:
        kv.insert(0, (t(req, "rq.urgent_reason"), f'<span class="rq-urg">{esc(t(req, "rq.urgent"))}</span> {esc(r["urgent_reason"])}'))
    if r["result_note"]:
        kv.append((t(req, "rq.result"), esc(r["result_note"])))
    if r["close_reason"] and r["status"] in ("rejected", "cancelled"):
        kv.append((t(req, "rq.reason"), esc(r["close_reason"])))
    rr = _rows("r.id=?", (r["id"],))[0]
    meta = (f'<div class="rq-meta"><div><span>{esc(t(req, "rq.col_route"))}</span>{_dot(rr["fname"], rr["fcolor"])} → {_dot(rr["tname"], rr["tcolor"])}</div>'
            f'<div><span>{esc(t(req, "col.waiting_on"))}</span>{"—" if r["status"] in CLOSED else _av(r["waiting_on_user_id"], rr["wname"], rr["wavatar"]) + esc(rr["wname"] or "—")}</div>'
            f'<div><span>{esc(t(req, "common.due"))}</span>{due_text(req, rr)}</div>'
            f'<div><span>{esc(t(req, "rq.requester"))}</span>{esc(rr["qname"] or "—")}</div>'
            f'<div><span>{esc(t(req, "rq.assignee"))}</span>{esc(rr["aname"] or "—")}</div>'
            f'<div><span>{esc(t(req, "common.status"))}</span>{stage_pill(req, r)}</div></div>')
    acts = action_forms(req, u, r)
    cform = ""
    if perms.can_comment_request(u, r):
        cform = (f'<form method="post" action="{esc(link(req, "/requests/%d/action" % r["id"]))}" class="rq-cform">{ui.csrf_input(req)}'
                 f'<input type="hidden" name="action" value="comment"><input type="hidden" name="back" value="{esc(_href(req, open=r["id"]))}">'
                 f'<textarea name="body" rows="2" required placeholder="{esc(t(req, "req.comment_ph"))}"></textarea>'
                 f'<button class="btn sm ghost">{esc(t(req, "req.comment"))}</button></form>')
    close = esc(_href(req, open=""))
    return (f'<a class="rq-scrim" href="{close}" aria-label="{esc(t(req, "common.close"))}"></a>'
            f'<aside class="rq-drawer" role="dialog" aria-label="{esc(r["number"])}"><div class="rq-dh"><code>{esc(r["number"])}</code>'
            f'<a class="rq-x" href="{close}" aria-label="{esc(t(req, "common.close"))}">×</a></div>'
            f'<h2>{esc(r["title"])}</h2>{meta}'
            + "".join(f'<div class="rq-kv"><span>{esc(k)}</span><p>{v}</p></div>' for k, v in kv)
            + (f'<div class="rq-dacts">{acts}</div>' if acts else "")
            + f'<h3>{esc(t(req, "rq.history"))}</h3><ul class="rq-hist">{"".join(hist)}</ul>{cform}</aside>')


def _user(uid):
    x = db.q1("SELECT full_name FROM users WHERE id=?", (uid,))
    return x["full_name"] if x else "—"


def top_tabs(req, active):
    """Messenger'ning eski tablari (Yozish / Arizalar / Kelganlar / Yuborganlarim) - o'zgarmaydi."""
    from .views_messenger import _subnav
    return _subnav(req, active)


def list_page(req):
    u = req.user
    views = ["todo", "sent"] + (["dept"] if can_view_dept(u) else []) + (["all"] if sees_all(u) else [])
    view = req.query.get("view") or "todo"
    if view not in views:
        if view in VIEWS:
            raise HTTPError(403)
        view = "todo"
    state = "closed" if req.query.get("state") == "closed" and view != "todo" else "active"
    q = (req.query.get("q") or "").strip()[:100]
    dsel = int(req.query["dept"]) if view == "all" and (req.query.get("dept") or "").isdigit() else None
    hl = int(req.query["hl"]) if (req.query.get("hl") or "").isdigit() else None
    groups = todo_groups(u)
    ntodo = sum(len(v) for v in groups.values())
    badges = {"todo": ntodo, "dept": dept_new_count(u) if "dept" in views else 0}
    seg = "".join(f'<a class="{"on" if v == view else ""}" href="{esc(link(req, "/requests" + ("?view=" + v if v != "todo" else "")))}">'
                  f'{esc(t(req, "view." + v))}{f"<b>{badges[v]}</b>" if badges.get(v) else ""}</a>' for v in views)
    right = ""
    if view != "todo":
        tog = "".join(f'<a class="{"on" if s == state else ""}" href="{esc(_href(req, state=s if s == "closed" else "", open=""))}">'
                      f'{esc(t(req, "toggle." + s))}</a>' for s in ("active", "closed"))
        dsel_html = ""
        if view == "all":
            opts = ui.options(ui.form_depts(selected={dsel} if dsel else ()), dsel, empty=t(req, "common.all_departments"))
            dsel_html = f'<select name="dept" data-autosubmit aria-label="{esc(t(req, "common.department"))}">{opts}</select>'
        right = (f'<div class="rq-tog">{tog}</div><form class="rq-search" method="get" role="search"><input type="hidden" name="view" value="{view}">'
                 f'{f"<input type=hidden name=state value=closed>" if state == "closed" else ""}{dsel_html}'
                 f'<input type="search" name="q" value="{esc(q)}" placeholder="{esc(t(req, "rq.search_ph"))}" aria-label="{esc(t(req, "rq.search_ph"))}"></form>')
    if view == "todo":
        rows_all = [r for g in ("assign", "do", "confirm") for r in groups[g]]
        if q:
            ql = q.casefold()
            rows_all = [r for r in rows_all if ql in (r["number"] + r["title"]).casefold()]
        body = ""
        for g in ("assign", "do", "confirm"):
            rows = [r for r in groups[g] if r in rows_all]
            if rows:
                body += (f'<section class="rq-group"><h3>{esc(t(req, "group." + g))} <b>{len(rows)}</b></h3>'
                         f'{table(req, u, rows, todo=True, hl=hl)}</section>')
        total = len(rows_all)
        if not body:
            body = (f'<div class="card rq-empty"><div class="rq-empty-ic">✓</div><b>{esc(t(req, "empty.todo"))}</b>'
                    f'<a href="{esc(link(req, "/requests?view=sent"))}">{esc(t(req, "view.sent"))} →</a></div>')
    else:
        rows = view_rows(u, view, state, q, dsel)
        total = len(rows)
        body = f'<div class="card rq-card">{table(req, u, rows, hl=hl) or ui.empty(req)}</div>'
    bar = (f'<div class="rq-bar"><nav class="rq-seg">{seg}</nav>{right}'
           f'<span class="rq-n">{esc(t(req, "fb.total"))}: <b>{total}</b></span></div>')
    toast = ""
    if hl and req.query.get("sent") == "1":
        x = db.q1("SELECT r.number, d.name FROM requests r JOIN departments d ON d.id=r.to_department_id WHERE r.id=? AND r.requester_id=?", (hl, u["id"]))
        if x:
            toast = f'<div class="flash ok rq-toast">{esc(t(req, "rq.sent_to", dept=x["name"], num=x["number"]))}</div>'
    dr = ""
    if (req.query.get("open") or "").isdigit():
        r = db.q1("SELECT * FROM requests WHERE id=?", (int(req.query["open"]),))
        if r and perms.can_view_request(u, r):
            dr = drawer(req, u, r)
    act = f'<a class="btn" href="{esc(link(req, "/requests/new"))}">+ {esc(t(req, "req.new"))}</a>'
    title = t(req, "nav.messenger")
    page = ui.layout(req, title, top_tabs(req, "/requests") + toast + bar + body + dr, act)
    if ntodo:
        page = page.replace(f"<title>{esc(title)} · MOS</title>", f"<title>({ntodo}) {esc(title)} · MOS</title>", 1)
    return page


def open_request(req, rid):
    """Eski havola /requests/<id> -> tegishli ko'rinishda tortma ochiladi."""
    u = req.user
    r = db.q1("SELECT * FROM requests WHERE id=?", (rid,))
    if not r:
        raise HTTPError(404)
    require(perms.can_view_request(u, r))
    if r["waiting_on_user_id"] == u["id"] and r["status"] in ACTIVE:
        view = "todo"
    elif r["requester_id"] == u["id"] or r["from_department_id"] in my_depts(u):
        view = "sent"
    elif r["to_department_id"] in my_depts(u):
        view = "dept"
    elif sees_all(u):
        view = "all"
    else:
        view = "sent"
    extra = {"view": view if view != "todo" else None, "open": r["id"], "state": "closed" if r["status"] in CLOSED and view != "todo" else None}
    for k in ("ok", "err"):
        if req.query.get(k):
            extra[k] = req.query[k]
    raise Redirect(link(req, "/requests?" + qs(**{k: v for k, v in extra.items() if v})))


def action(req, rid):
    u = req.user
    r = db.q1("SELECT * FROM requests WHERE id=?", (rid,))
    if not r:
        raise HTTPError(404)
    require(perms.can_view_request(u, r))
    a = req.f("action")
    back = req.f("back") or ""
    if not back.startswith("/requests"):
        back = f"/requests/{r['id']}"
    sep = "&" if "?" in back else "?"
    if a == "comment":
        body = req.f("body").strip()[:4000]
        require(bool(body))
        db.ex("INSERT INTO request_comments(request_id, author_id, body, created_at) VALUES (?,?,?,?)", (r["id"], u["id"], body, db.now()))
        event(r["id"], u["id"], "note", None, None, note=body[:500])
        notify({r["requester_id"], r["assignee_id"], *heads(r["to_department_id"])}, "rq.n_comment", r, u["id"])
        raise Redirect(back)
    if a not in ("assign", "reject", "cancel", "reassign", "due", "done", "confirm", "sendback"):
        raise Conflict()
    form = {k: req.f(k) for k in ("assignee", "due", "due_reason", "reason", "note", "link")}
    err = apply(u, r, a, form)
    if err:
        raise Redirect(back + sep + "err=" + err)
    raise Redirect(back + sep + "ok=common.saved")


# ------------------------------------------------------------------ yangi so'rov
def urgent_active(u):
    return db.q1("SELECT COUNT(*) c FROM requests WHERE requester_id=? AND urgent=1 AND status IN ('new','accepted','in_progress','done')",
                 (u["id"],))["c"]


def next_number(to):
    pre = (to["code"] or "REQ").upper()[:4]
    n = 0
    for r in db.q("SELECT number FROM requests WHERE number LIKE ?", (pre + "-%",)):
        tail = r["number"].split("-")[-1]
        if tail.isdigit():
            n = max(n, int(tail))
    return f"{pre}-{n + 1:04d}"


def validate(vals, nowdt, u, mine_ids):
    """Server tekshiruvi (mijozdagi bilan bir xil qoidalar). {maydon: xato kaliti}."""
    e = {}
    if not vals["to"]:
        e["to"] = "rq.v_to"
    elif vals["to"] in mine_ids and vals["to"] == vals["from"]:
        e["to"] = "req.err_same"
    if not (MIN_TITLE <= len(vals["title"]) <= MAX_TITLE):
        e["title"] = "rq.v_title"
    if len(vals["need"]) < MIN_NEED:
        e["need"] = "rq.v_need"
    if len(vals["done_when"]) < MIN_DONE:
        e["done_when"] = "rq.v_done"
    d = _parse_due(vals["due"])
    if not d or d < nowdt + timedelta(hours=1):
        e["due"] = "rq.v_due"
    if vals["urgent"]:
        if len(vals["urgent_reason"]) < MIN_REASON:
            e["urgent_reason"] = "rq.v_urgent"
        elif urgent_active(u) >= MAX_URGENT:
            e["urgent"] = "rq.v_urgent_max"
    return e


def new_page(req, kind_tabs):
    u = req.user
    mine = db.q("""SELECT d.* FROM memberships m JOIN departments d ON d.id=m.department_id
                   WHERE m.user_id=? AND d.is_active=1 ORDER BY m.is_primary DESC, d.name""", (u["id"],))
    if not mine and sees_all(u):
        mine = ui.form_depts()
    require(bool(mine))
    mine_ids = {d["id"] for d in mine}
    vals = {"from": mine[0]["id"], "to": int(req.query["to"]) if (req.query.get("to") or "").isdigit() else None,
            "title": "", "need": "", "done_when": "", "due": _dt_default(), "urgent": False, "urgent_reason": ""}
    src = db.q1("SELECT * FROM requests WHERE id=?", (int(req.query["copy"]) if (req.query.get("copy") or "").isdigit() else 0,))
    if src and req.method == "GET" and perms.can_view_request(u, src):
        vals.update({"to": src["to_department_id"], "title": src["title"], "need": src["description"], "done_when": src["done_when"]})
    errs = {}
    if req.method == "POST":
        vals = {"from": req.fi("from") or mine[0]["id"], "to": req.fi("to"), "title": req.f("title").strip(), "need": req.f("need").strip()[:5000],
                "done_when": req.f("done_when").strip()[:2000], "due": req.f("due"), "urgent": req.f("urgent") == "1",
                "urgent_reason": req.f("urgent_reason").strip()[:500]}
        if vals["from"] not in mine_ids:
            raise HTTPError(403)
        if vals["to"] and not db.q1("SELECT 1 FROM departments WHERE id=? AND is_active=1", (vals["to"],)):
            vals["to"] = None
        errs = validate(vals, db.local_now(), u, mine_ids)
        if vals["to"] == vals["from"]:
            errs["to"] = "req.err_same"
        if not errs:
            now = db.now()
            to = db.q1("SELECT * FROM departments WHERE id=?", (vals["to"],))
            d = _parse_due(vals["due"])
            rid = db.ex("""INSERT INTO requests(number, title, description, done_when, from_department_id, to_department_id, requester_id,
                           priority, due_date, due_at, urgent, urgent_reason, status, kind, stage_changed_at, created_at, updated_at)
                           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                        ("tmp-" + now + str(u["id"]), vals["title"], vals["need"], vals["done_when"], vals["from"], vals["to"], u["id"],
                         "urgent" if vals["urgent"] else "normal", d.strftime("%Y-%m-%d"), d.strftime("%Y-%m-%d %H:%M"),
                         int(vals["urgent"]), vals["urgent_reason"] if vals["urgent"] else "", "new", "work", now, now, now))
            number = next_number(to)
            db.ex("UPDATE requests SET number=? WHERE id=?", (number, rid))
            recompute(rid)
            r = db.q1("SELECT * FROM requests WHERE id=?", (rid,))
            event(rid, u["id"], "created", None, "new")
            db.audit(u["id"], "Request", rid, None, dict(r))
            notify([r["waiting_on_user_id"]], "rq.n_new", r, u["id"])
            raise Redirect(link(req, "/requests?" + qs(view="sent", hl=rid, sent=1)))
    all_depts = ui.form_depts(selected={vals.get("to"), vals["from"]})

    def err(k):
        return f'<small class="rq-ferr">{esc(t(req, errs[k]))}</small>' if k in errs else ""

    from_field = ""
    if len(mine) > 1:
        from_field = ui.field(t(req, "req.from"), f'<select name="from" required>{ui.options(mine, vals["from"])}</select>')
    else:
        from_field = f'<input type="hidden" name="from" value="{mine[0]["id"]}">'
    to_opts = ui.options([d for d in all_depts if not (len(mine) == 1 and d["id"] == mine[0]["id"])], vals["to"], empty=t(req, "rq.ph_to"))
    nowmin = (db.local_now() + timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M")
    due_v = vals["due"].replace(" ", "T")[:16] if vals["due"] else ""
    form = f"""<form method="post" class="card form rq-form" data-rqform novalidate>{ui.csrf_input(req)}
{f'<div class="flash err">{esc(t(req, "rq.fix_errors"))}</div>' if errs else ''}
<p class="lead">{esc(t(req, "rq.form_lead"))}</p>
{from_field}
<label class="fld"><span>1 · {esc(t(req, "rq.f_to"))}</span><select name="to" required data-rule="req">{to_opts}</select>
<small class="rq-rule" data-for="to">{esc(t(req, "rq.v_to"))}</small>{err("to")}</label>
<label class="fld"><span>2 · {esc(t(req, "rq.f_title"))}</span><input name="title" maxlength="{MAX_TITLE}" data-min="{MIN_TITLE}" value="{esc(vals["title"])}" placeholder="{esc(t(req, "rq.ph_title"))}">
<small class="rq-rule" data-for="title">{esc(t(req, "rq.v_title"))}</small>{err("title")}</label>
<label class="fld"><span>3 · {esc(t(req, "rq.f_need"))}</span><textarea name="need" rows="4" data-min="{MIN_NEED}" placeholder="{esc(t(req, "rq.ph_need"))}">{esc(vals["need"])}</textarea>
<small class="rq-rule" data-for="need">{esc(t(req, "rq.v_need"))}</small>{err("need")}</label>
<label class="fld"><span>4 · {esc(t(req, "rq.f_done"))}</span><textarea name="done_when" rows="2" data-min="{MIN_DONE}" placeholder="{esc(t(req, "rq.ph_done"))}">{esc(vals["done_when"])}</textarea>
<small class="rq-rule" data-for="done_when">{esc(t(req, "rq.v_done"))}</small>{err("done_when")}</label>
<label class="fld"><span>5 · {esc(t(req, "common.due"))}</span><input type="datetime-local" name="due" min="{nowmin}" value="{esc(due_v)}" data-rule="due">
<small class="rq-rule" data-for="due">{esc(t(req, "rq.v_due"))}</small>{err("due")}</label>
<label class="fw-sos rq-urgent"><input type="checkbox" name="urgent" value="1"{" checked" if vals["urgent"] else ""}><span class="fw-sw" aria-hidden="true"><i></i></span>
<span class="fw-sos-t"><b>6 · {esc(t(req, "rq.urgent"))}</b><small>{esc(t(req, "rq.urgent_hint", n=MAX_URGENT))}</small></span></label>
{err("urgent")}
<label class="fld rq-ureason"><span>{esc(t(req, "rq.ph_urgent"))}</span><input name="urgent_reason" maxlength="500" data-min="{MIN_REASON}" data-if="urgent" value="{esc(vals["urgent_reason"])}">
<small class="rq-rule" data-for="urgent_reason">{esc(t(req, "rq.v_urgent"))}</small>{err("urgent_reason")}</label>
<button class="btn" data-send>{esc(t(req, "req.send"))}</button></form>"""
    return ui.layout(req, t(req, "req.new"), kind_tabs + form)


# ------------------------------------------------------------------ taymerlar (har daqiqa run.py dan; har qoida bir marta)
def _fired(rid, rule):
    return bool(db.q1("SELECT 1 FROM request_events WHERE request_id=? AND type='escalated' AND data LIKE ?", (rid, f'%"rule": "{rule}"%')))


def _fire(r, rule, uids, key, level=None):
    event(r["id"], None, "escalated", STAGE[r["status"]], STAGE[r["status"]], rule=rule)
    if level is not None:
        db.ex("UPDATE requests SET escalation_level=MAX(escalation_level, ?) WHERE id=?", (level, r["id"]))
    fid = perms.founder_id()
    notify([x for x in uids if x and x != fid], key, r)       # asoschi taymerlardan xabar olmaydi


def _dt(v):
    try:
        return datetime.strptime((v or "")[:16], "%Y-%m-%d %H:%M")
    except ValueError:
        return None


def run_timers(now=None):
    """Eslatma, eskalatsiya va 72 soatlik avtomatik yopish (9-bo'lim). Qaytaradi: nechta qoida ishladi."""
    now = now or db.local_now()
    mig = db.q1("SELECT applied_at FROM migrations WHERE key='requests_v2'") if db.q1(
        "SELECT 1 FROM sqlite_master WHERE name='migrations'") else None
    mig_at = _dt(mig["applied_at"]) if mig else None
    n = 0
    for r in db.q("SELECT * FROM requests WHERE status IN ('new','accepted','in_progress','done') AND kind!='money'"):
        urg = bool(r["urgent"])
        if r["status"] in ("new", "accepted"):
            start = max([x for x in (_dt(r["created_at"]), mig_at) if x] or [now])
            h1, h2 = (2, 4) if urg else (24, 48)
            hs = heads(r["to_department_id"])
            if now >= start + timedelta(hours=h2) and not _fired(r["id"], "new_l2"):
                _fire(r, "new_l2", coo_ids(), "rq.n_esc_coo", 2)
                n += 1
            elif now >= start + timedelta(hours=h1) and not _fired(r["id"], "new_l1") and not _fired(r["id"], "new_l2"):
                # Boshliqning o'zi chief bo'lsa (yoki boshliq yo'q) - darhol COO
                _fire(r, "new_l1", hs or coo_ids(), "rq.n_remind_head", 1)
                n += 1
        elif r["status"] == "in_progress":
            due = _dt(r["due_at"])
            if not due:
                continue
            if now >= due + timedelta(hours=4 if urg else 24) and not _fired(r["id"], "late_l2"):
                _fire(r, "late_l2", coo_ids(), "rq.n_esc_coo", 2)
                n += 1
            elif now >= due and not _fired(r["id"], "late_l0") and not _fired(r["id"], "late_l2"):
                _fire(r, "late_l0", [r["assignee_id"]] + heads(r["to_department_id"]), "rq.n_overdue")
                n += 1
        elif r["status"] == "done":
            done = max([x for x in (_dt(r["done_at"]), ) if x] or [now])
            if now >= done + timedelta(hours=72):
                ts = now.strftime("%Y-%m-%d %H:%M:%S")
                db.ex("""UPDATE requests SET status='closed', auto_closed=1, closed_at=?, stage_changed_at=?, updated_at=?,
                         waiting_on_user_id=NULL WHERE id=? AND status='done'""", (ts, ts, ts, r["id"]))
                event(r["id"], None, "auto_closed", "to_confirm", "closed")
                if r["task_id"]:
                    db.ex("UPDATE tasks SET status='done', updated_at=? WHERE id=? AND status!='done'", (ts, r["task_id"]))
                notify([r["requester_id"], r["assignee_id"]], "rq.n_auto_closed", r)
                n += 1
            elif now >= done + timedelta(hours=24) and not _fired(r["id"], "confirm_24"):
                _fire(r, "confirm_24", [r["requester_id"]], "rq.n_remind_confirm")
                n += 1
    return n
