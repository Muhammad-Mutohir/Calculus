"""Inner Circle: a'zolar ro'yxati (bo'limlar bo'yicha guruhlangan), profil, Fozil rank va "Away".

Ko'rinish qatlamlari (M Culture spetsifikatsiyasi):
- hamma: rasm, ism, kasb, bo'lim, Fozil rank, bandlik (Free/Busy/Away), aloqa (Telegram, telefon), tug'ilgan kun (kun+oy)
- o'zi, boshlig'i, rahbariyat: ish natijalari (topshirgan, o'z vaqtida)
- oylik: perms.can_view_salary;  maxfiy (pasport, JSHSHIR, to'liq sana, manzil): perms.can_view_private
- HR yozuvlari: Founder/CEO va M Culture
"""
from . import db, dept_cards, fozil, perms, perms_v2, ui
from . import perms_v2 as P2
from .i18n import t
from .perms import require
from .views_core import _avatar, _bday_badge, _bday_next, _bday_text, _birthdays, _dmy, _people_tabs, _people_work, _worker_ids
from .web import HTTPError, Redirect, esc, hours, link, money, route, safe_int, valid_date

AWAY_REASONS = ("vacation", "sick", "study", "trip", "personal")


STATUSES = ("free", "busy", "away")


def is_away(r):
    if r["status_override"] == "away":
        return not r["away_until"] or r["away_until"] >= db.today()
    return bool(r["away_until"]) and r["away_until"] >= db.today()


def status_of(r, n_active):
    """Yagona qoida: Yo'q (qo'lda yoki sana bilan) > qo'lda Bo'sh/Band > sig'im bo'yicha (faol vazifalar >= sig'im -> Band)."""
    if is_away(r):
        return "away"
    if r["status_override"] in ("free", "busy"):
        return r["status_override"]
    return "busy" if n_active >= max(1, r["capacity"] or 5) else "free"


def can_set_away(u, target):
    """Holatni (Bo'sh/Band/Yo'q) belgilash: o'zi, Founder/CEO, COO, Chief Officer (boshliq) va Dept Manager (lead) o'z bo'limida."""
    if u is None or target is None:
        return False
    if u["id"] == target["id"] or perms.is_ceo(u) or perms.is_coo_any(u):
        return True
    mine = perms.head_dept_ids(u) | (perms.member_dept_ids(u) if perms.is_lead(u) else set())
    return bool(mine & perms.user_dept_ids(target["id"]))


def _active_counts(ids):
    if not ids:
        return {}
    q = ",".join(str(int(i)) for i in ids)
    return {r["a"]: (r["n"], r["w"]) for r in db.q(f"""SELECT assignee_id a, COUNT(*) n, SUM(CASE WHEN status='in_progress' THEN 1 ELSE 0 END) w
                                                       FROM tasks WHERE archived_at IS NULL AND status!='done' AND assignee_id IN ({q})
                                                       GROUP BY assignee_id""")}


def status_note(req, r, n_active):
    st = status_of(r, n_active)
    note = r["status_note"] or (t(req, "away." + r["away_reason"]) if r["away_reason"] in AWAY_REASONS else "")
    if st == "away":
        until = t(req, "away.until", d=_bday_text(req, r["away_until"])) if r["away_until"] else ""
        return st, " · ".join(x for x in (note, until) if x)
    if r["status_override"] in ("free", "busy") and note:
        return st, note
    return st, t(req, "ppl.load_of", n=n_active, c=max(1, r["capacity"] or 5))


def _avail(req, r, active):
    """Free / Busy / Away + izoh: "2 / 5 vazifa", qo'lda yozilgan sabab yoki "Imtihon · 12-dek gacha"."""
    st, note = status_note(req, r, active[0])
    return st, f'<span class="av-st {st}"><i></i>{esc(t(req, "ppl." + st))}</span><small>{esc(note)}</small>'


def _org_rank_key(r, founder_id):
    """Tashkiliy rank kaliti: '1'..'5' yoki 'admin' (filtr va ko'rsatish uchun)."""
    if founder_id and r["id"] == founder_id:
        return "1"
    rk = perms_v2.rank(r)
    return "admin" if rk is None else str(rk)


def _rank_cell(req, r, founder):
    """Tashkiliy rol: 'IV · Bo'lim menejeri'. Fozil zinapoyasi profil sahifasida qoladi."""
    return f'<span class="rk-cell"><b>{esc(ui.person_rank(req, r))}</b></span>'


def _contact(req, r):
    out = []
    if r["telegram"]:
        out.append(f'<a class="ic-btn" href="https://t.me/{esc(r["telegram"])}" target="_blank" rel="noopener noreferrer" '
                   f'title="Telegram" aria-label="Telegram">{ui.icon("send", 18)}</a>')
    if r["phone"]:
        out.append(f'<a class="ic-btn" href="tel:{esc(r["phone"].replace(" ", ""))}" title="{esc(r["phone"])}" '
                   f'aria-label="{esc(t(req, "user.phone"))}">{ui.icon("phone", 18)}</a>')
    return "".join(out)


def _menu(req, u, r):
    items = [f'<a href="{esc(link(req, "/users/%d" % r["id"]))}">{esc(t(req, "user.profile"))}</a>']
    if perms.can_edit_user(u, r):
        items.append(f'<a href="/users/{r["id"]}/edit">{esc(t(req, "common.edit"))}</a>')
    if can_set_away(u, r):
        items.append(f'<a href="{esc(link(req, "/users/%d?away=1#away" % r["id"]))}">{esc(t(req, "st.menu"))}</a>')
    if fozil.can_change(u, r):
        items.append(f'<a href="{esc(link(req, "/users/%d?rank=1#rank" % r["id"]))}">{esc(t(req, "fz.change"))}</a>')
    if perms.can_edit_user(u, r) and r["id"] != u["id"]:
        items.append(f'<form method="post" action="/users/{r["id"]}/toggle" data-confirm="{esc(t(req, "ppl.confirm_toggle"))}">'
                     f'{ui.csrf_input(req)}<button class="danger">'
                     f'{esc(t(req, "ppl.deactivate" if r["is_active"] else "ppl.activate"))}</button></form>')
    return (f'<details class="kmenu"><summary aria-label="{esc(t(req, "board.menu"))}">⋮</summary>'
            f'<div class="kmenu-pop">{"".join(items)}</div></details>')


@route("/users")
def users(req):
    u = req.user
    if req.query.get("tab") in ("work", "activity"):
        return work_tab(req)
    dept = safe_int(req.query.get("dept"))
    free_now = req.query.get("free") == "1"
    sort = req.query.get("sort") if req.query.get("sort") in ("dept", "approved", "name") else "dept"
    q = " ".join((req.query.get("q") or "").split())[:80].casefold()
    workers = _worker_ids()
    founder = perms.founder_id()
    rows = [r for r in db.q("""SELECT u.*, (SELECT COUNT(*) FROM tasks t WHERE t.assignee_id=u.id AND t.approved_at >= date('now','-90 day')) appr,
                                      (SELECT group_concat(s.name, ', ') FROM seats s WHERE s.owner_id=u.id) seats
                               FROM users u ORDER BY u.full_name""")
            if r["id"] in workers and r["id"] != founder and (r["is_active"] or perms.can_edit_user(u))]
    ms = {}
    for m in db.q("""SELECT m.user_id, m.is_primary, m.is_head, d.* FROM memberships m JOIN departments d ON d.id=m.department_id
                     WHERE d.is_active=1 ORDER BY m.is_primary DESC, d.name"""):
        ms.setdefault(m["user_id"], []).append(m)
    act = _active_counts([r["id"] for r in rows])
    # Sarlavha statistikasi - filtrlardan oldin, butun Inner Circle bo'yicha
    n_free = n_busy = n_away = 0
    stat = {}
    for r in rows:
        if not r["is_active"]:
            continue
        st, _ = _avail(req, r, act.get(r["id"], (0, 0)))
        stat[r["id"]] = st
        n_free += st == "free"
        n_busy += st == "busy"
        n_away += st == "away"
    shown = []
    for r in rows:
        mine = ms.get(r["id"], [])
        if dept and dept not in [m["id"] for m in mine]:
            continue
        if free_now and stat.get(r["id"]) != "free":
            continue
        if q and not any(q in (v or "").casefold() for v in (r["full_name"], r["profession"], r["seats"], r["telegram"],
                                                              ui.person_rank(req, r), *[m["name"] for m in mine])):
            continue
        shown.append(r)

    def row(r):
        mine = ms.get(r["id"], [])
        prim = mine[0] if mine else None
        is_f = r["id"] == founder
        badges = ""
        if is_f:
            badges += f'<span class="tag dark">{esc(t(req, "fz.founder"))}</span>'
        elif prim and prim["is_head"]:
            badges += f'<span class="tag">{esc(t(req, "fz.head"))}</span>'
        for m in mine[1:2]:
            badges += f'<span class="tag ghost">+ {esc(m["name"])}</span>'
        if not r["is_active"]:
            badges += f'<span class="tag ghost">{esc(t(req, "common.inactive"))}</span>'
        _, av = _avail(req, r, act.get(r["id"], (0, 0)))
        href = esc(link(req, "/users/%d" % r["id"]))
        return (f'<div class="ic-row{" off" if not r["is_active"] else ""}">'
                f'<a class="ic-who" href="{href}">{_avatar(req, r, prim["color"] if prim else None)}<span class="ic-nm">'
                f'<b>{esc(r["full_name"])}</b>{badges}{_bday_badge(req, r)}'
                f'<small>{esc(r["profession"] or ui.role_label(req, r["role"], r))}</small></span></a>'
                f'<div class="ic-av" data-l="{esc(t(req, "fz.availability"))}">{av}</div>'
                f'<div class="ic-ct">{_contact(req, r)}{_menu(req, u, r)}</div></div>')

    body = []
    if sort == "dept":
        top = [r for r in shown if r["id"] == founder]
        body += [row(r) for r in top]
        groups = {}
        for r in shown:
            if r["id"] == founder:
                continue
            mine = ms.get(r["id"], [])
            key = mine[0]["id"] if mine else 0
            groups.setdefault(key, []).append(r)
        depts = {d["id"]: d for d in db.q("SELECT * FROM departments")}
        order = sorted(groups, key=lambda k: (dept_cards.ORDER.index(depts[k]["code"]) if k in depts and depts[k]["code"] in dept_cards.ORDER else 50,
                                              depts[k]["name"] if k in depts else "~"))
        for k in order:                  # faqat a'zosi bor bo'limlar chiqadi
            people = groups[k]
            d = depts.get(k)
            heads = [p["full_name"] for p in people if any(m["id"] == k and m["is_head"] for m in ms.get(p["id"], []))]
            free = sum(1 for p in people if stat.get(p["id"]) == "free")
            right = " · ".join(x for x in ((t(req, "fz.head_is", n=heads[0]) if heads else ""), t(req, "fz.n_free", n=free)) if x)
            name = (f'<i style="background:{esc(d["color"])}"></i><b>{esc(d["name"])}</b>' if d else f'<b>{esc(t(req, "fz.no_dept"))}</b>')
            body.append(f'<div class="ic-group">{name}<span class="muted"> · {len(people)}</span><span class="ic-gr">{esc(right)}</span></div>')
            body += [row(r) for r in people]
    else:
        shown.sort(key=(lambda r: (-r["appr"], r["full_name"])) if sort == "approved" else (lambda r: r["full_name"]))
        body += [row(r) for r in shown]

    # Filtrlar: qidiruv, "Hozir bo'sh", Fozil rank, saralash; pastda - faqat a'zosi bor bo'limlar
    def url(**kw):
        cur = {"q": req.query.get("q") or "", "dept": dept or "", "free": "1" if free_now else "", "sort": sort if sort != "dept" else ""}
        cur.update(kw)
        from urllib.parse import urlencode
        qs_ = urlencode({k: v for k, v in cur.items() if v not in ("", None, 0)})
        return link(req, "/users" + ("?" + qs_ if qs_ else ""))
    used = {}
    for r in rows:
        for m in ms.get(r["id"], []):
            used[m["id"]] = m
    used_sorted = sorted(used.values(), key=lambda m: (dept_cards.ORDER.index(m["code"]) if m["code"] in dept_cards.ORDER else 50, m["name"]))
    depts_sel = ui.options(used_sorted, dept, empty=t(req, "common.all_departments"))
    sorts = ui.opt_list([("dept", t(req, "fz.sort_dept")), ("approved", t(req, "ppl.sort_approved")), ("name", t(req, "ppl.sort_name"))], sort)
    hidden = f'<input type="hidden" name="free" value="1">' if free_now else ""
    filt = (f'<form class="ic-filters" method="get" role="search">{hidden}'
            f'<input type="search" name="q" value="{esc(req.query.get("q") or "")}" placeholder="{esc(t(req, "fz.search"))}" aria-label="{esc(t(req, "fz.search"))}">'
            f'<a class="chip free{" on" if free_now else ""}" href="{esc(url(free="" if free_now else "1"))}"><i></i>{esc(t(req, "fz.free_now"))}</a>'
            f'<select name="dept" data-autosubmit aria-label="{esc(t(req, "nav.departments"))}">{depts_sel}</select>'
            f'<select name="sort" data-autosubmit aria-label="{esc(t(req, "fz.sort"))}">{sorts}</select></form>')
    head = (f'<div class="ic-head"><span class="muted">{esc(t(req, "fz.cols.member"))}</span>'
            f'<span class="muted">{esc(t(req, "fz.availability"))}</span><span class="muted">{esc(t(req, "fz.contact"))}</span></div>')
    table = f'<div class="ic-list card">{head}{"".join(body)}</div>' if body else ui.card("", ui.empty(req))
    counts = (f'<span class="ic-stats"><b>{n_free + n_busy + n_away}</b> {esc(t(req, "fz.members"))} '
              f'<b class="free">{n_free}</b> {esc(t(req, "ppl.free"))} <b class="busy">{n_busy}</b> {esc(t(req, "ppl.busy"))} '
              f'<b>{n_away}</b> {esc(t(req, "ppl.away"))}</span>')
    acts = counts + (f'<a class="btn" href="/users/new">+ {esc(t(req, "ppl.add"))}</a>' if perms.can_add_member(u) else "")
    return ui.layout(req, t(req, "ppl.title", n=n_free + n_busy + n_away), _people_tabs(req, "list") + _birthdays(req, rows) + filt + table, acts)


# ---------------- Ish tabi ----------------
REVIEW_TARGET_H = 48


def _spark(weeks):
    """4 haftalik topshirilgan ball - kichik ustunlar (oxirgi hafta o'ngda)."""
    m = max(weeks) or 1
    bars = "".join(f'<rect x="{i * 7}" y="{20 - max(2, round(v * 20 / m))}" width="5" height="{max(2, round(v * 20 / m))}" rx="1"/>'
                   for i, v in enumerate(weeks))
    return f'<svg class="spark" width="26" height="20" viewBox="0 0 26 20" aria-hidden="true">{bars}</svg>'


def work_tab(req):
    """Ish: kim qancha yuklangan (hammaga - kelishib ishlash uchun), tekshiruv kutayotganlar, muddati o'tganlar va
    30 kunda topshirilgan ball (o'zi, bo'lim boshlig'i, asoschi). Ish ma'lumoti rankni avtomatik oshirmaydi - faqat dalil."""
    from .views_work import task_points
    u = req.user
    workers = _worker_ids()
    founder = perms.founder_id()
    dept = safe_int(req.query.get("dept"))
    today = db.today()
    people = [r for r in db.q("SELECT * FROM users WHERE is_active=1 ORDER BY full_name") if r["id"] in workers and r["id"] != founder]
    ids = [r["id"] for r in people]
    act = _active_counts(ids)
    q_ids = ",".join(str(i) for i in ids) or "0"
    waiting, overdue = {}, {}
    for x in db.q(f"""SELECT t.assignee_id a, COALESCE(t.completed_at, t.updated_at) since, t.due_date, c.type ctype, t.status
                      FROM tasks t LEFT JOIN board_columns c ON c.id=t.column_id
                      WHERE t.archived_at IS NULL AND t.approved_at IS NULL AND t.status!='done' AND t.assignee_id IN ({q_ids})"""):
        if x["ctype"] in ("completed", "in_review") or (x["ctype"] is None and x["status"] == "review"):
            waiting.setdefault(x["a"], []).append(x["since"] or db.now())
        elif x["due_date"] and x["due_date"] < today:
            overdue[x["a"]] = overdue.get(x["a"], 0) + 1
    deliv = {}
    for x in db.q(f"""SELECT assignee_id a, size, approved_at, due_date, completed_at FROM tasks
                      WHERE approved_at >= date('now','-28 day') AND assignee_id IN ({q_ids})"""):
        d = deliv.setdefault(x["a"], {"pts": 0, "n": 0, "ok": 0, "due": 0, "weeks": [0, 0, 0, 0]})
        p = task_points(x["size"])
        d["pts"] += p
        from datetime import date
        try:
            days = (date.fromisoformat(today) - date.fromisoformat(x["approved_at"][:10])).days
        except ValueError:
            days = 0
        d["weeks"][max(0, 3 - min(3, days // 7))] += p
        if x["due_date"]:
            d["due"] += 1
            d["ok"] += (x["completed_at"] or x["approved_at"])[:10] <= x["due_date"]

    def age_days(ts):
        from datetime import datetime
        try:
            return max(0, (datetime.fromisoformat(db.now()[:19]) - datetime.fromisoformat(ts[:19])).days)
        except ValueError:
            return 0

    ms = {}
    for m in db.q("""SELECT m.user_id, m.is_primary, m.is_head, d.* FROM memberships m JOIN departments d ON d.id=m.department_id
                     WHERE d.is_active=1 ORDER BY m.is_primary DESC, d.name"""):
        ms.setdefault(m["user_id"], []).append(m)
    groups = {}
    for r in people:
        mine = ms.get(r["id"], [])
        if dept and dept not in [m["id"] for m in mine]:
            continue
        groups.setdefault(mine[0]["id"] if mine else 0, []).append(r)
    depts = {d["id"]: d for d in db.q("SELECT * FROM departments")}
    order = sorted(groups, key=lambda k: (dept_cards.ORDER.index(depts[k]["code"]) if k in depts and depts[k]["code"] in dept_cards.ORDER else 50,
                                          depts[k]["name"] if k in depts else "~"))
    tot = {"active": 0, "slots": 0, "wait": 0, "oldest": 0, "over": 0}
    rows = []
    for k in order:
        d = depts.get(k)
        ppl = groups[k]
        rv = None
        if d:
            rv = db.q1("SELECT id, full_name FROM users WHERE id=? AND is_active=1", (d["reviewer_id"],)) if d["reviewer_id"] else None
            rv = rv or db.q1("""SELECT u.id, u.full_name FROM memberships m JOIN users u ON u.id=m.user_id
                                WHERE m.department_id=? AND m.is_head=1 AND u.is_active=1 LIMIT 1""", (k,))
        w_all = [ts for p in ppl for ts in waiting.get(p["id"], [])]
        oldest = max((age_days(ts) for ts in w_all), default=0)
        first = rv["full_name"].split()[0] if rv else ""
        if w_all and not rv:
            info, cls = t(req, "wk.no_reviewer", n=len(w_all)), "bad"
        elif w_all:
            info, cls = t(req, "wk.waiting_info", n=len(w_all), d=oldest, r=first), ("warn" if oldest * 24 >= REVIEW_TARGET_H else "")
        else:
            info, cls = (t(req, "wk.reviewer", r=first) if rv else t(req, "wk.no_reviewer0")), ("" if rv else "bad")
        name = (f'<i style="background:{esc(d["color"])}"></i><b>{esc(d["name"])}</b>' if d else f'<b>{esc(t(req, "fz.no_dept"))}</b>')
        rows.append(f'<div class="wk-group">{name}<span class="wk-gi {cls}">{esc(info)}</span></div>')
        for p in ppl:
            n = act.get(p["id"], (0, 0))[0]
            cap = max(1, p["capacity"] or 5)
            st = status_of(p, n)
            tot["active"] += n
            tot["slots"] += max(0, cap - n) if st != "away" else 0
            ws = waiting.get(p["id"], [])
            tot["wait"] += len(ws)
            tot["oldest"] = max(tot["oldest"], max((age_days(x) for x in ws), default=0))
            stats = perms.can_view_work_stats(u, p["id"])
            ov = overdue.get(p["id"], 0)
            if stats:
                tot["over"] += ov
            pct = min(100, round(n * 100 / cap))
            bar_cls = "full" if n >= cap else ""
            w_age = max((age_days(x) for x in ws), default=0)
            wait = (f'<b>{len(ws)}</b> <span class="{"warn-t" if w_age * 24 >= REVIEW_TARGET_H else "muted"}">· {w_age}{esc(t(req, "wk.d"))}</span>'
                    if ws else '<span class="muted">—</span>')
            dv = deliv.get(p["id"])
            if stats:
                over = f'<b class="bad-t">{ov}</b>' if ov else '<span class="muted">—</span>'
                deliv_html = (f'<div class="wk-pts"><b>{dv["pts"]} {esc(t(req, "wk.pts"))}</b>{_spark(dv["weeks"])}</div>'
                              f'<small class="muted">{esc(t(req, "wk.ontime", a=dv["ok"], b=dv["due"]))}</small>') if dv else '<span class="muted">0</span>'
            else:
                over = deliv_html = '<span class="muted" title="' + esc(t(req, "wk.private")) + '">·</span>'
            away = f' <span class="tag ghost">{esc(t(req, "ppl.away"))}</span>' if st == "away" else ""
            rows.append(
                f'<div class="wk-row"><a class="wk-who" href="{esc(link(req, "/users/%d" % p["id"]))}">{_avatar(req, p, d["color"] if d else None)}'
                f'<b>{esc(p["full_name"])}</b>{fozil.icon(fozil.level_of(p), 18)}{away}</a>'
                f'<div class="wk-load" data-l="{esc(t(req, "wk.load"))}"><span>{n}/{cap}</span><div class="lbar {bar_cls}"><i style="width:{pct}%"></i></div></div>'
                f'<div data-l="{esc(t(req, "wk.waiting"))}">{wait}</div><div data-l="{esc(t(req, "wk.overdue"))}">{over}</div>'
                f'<div data-l="{esc(t(req, "wk.delivered"))}">{deliv_html}</div></div>')
    tiles = [(t(req, "wk.t_active"), str(tot["active"]), "", ""), (t(req, "wk.t_slots"), str(tot["slots"]), "", ""),
             (t(req, "wk.t_waiting"), str(tot["wait"]), t(req, "wk.oldest", d=tot["oldest"]) if tot["wait"] else "", "warn" if tot["oldest"] * 24 >= REVIEW_TARGET_H else "")]
    if perms.is_ceo(u) or perms.head_dept_ids(u) or perms.is_coo_any(u):
        tiles.append((t(req, "wk.t_overdue"), str(tot["over"]), "", "bad" if tot["over"] else ""))
    tl = "".join(f'<div class="wk-tile"><small>{esc(a)}</small><b class="{c}">{esc(b)}</b>{f"<span class={chr(34)}{c}{chr(34)}>{esc(x)}</span>" if x else ""}</div>'
                 for a, b, x, c in tiles)
    used = {}
    for r in people:
        for m in ms.get(r["id"], []):
            used[m["id"]] = m
    opts = ui.options(sorted(used.values(), key=lambda m: m["name"]), dept, empty=t(req, "common.all_departments"))
    filt = (f'<form class="ic-filters" method="get"><input type="hidden" name="tab" value="work">'
            f'<select name="dept" data-autosubmit>{opts}</select><span class="muted small">{esc(t(req, "wk.rules"))}</span></form>')
    head = (f'<div class="wk-head"><span>{esc(t(req, "fz.cols.member"))}</span><span>{esc(t(req, "wk.load"))}</span><span>{esc(t(req, "wk.waiting"))}</span>'
            f'<span>{esc(t(req, "wk.overdue"))}</span><span>{esc(t(req, "wk.delivered"))}</span></div>')
    body = f'<div class="wk-tiles">{tl}</div>{filt}<div class="card wk-list">{head}{"".join(rows)}</div>' if rows else ui.card("", ui.empty(req))
    return ui.layout(req, t(req, "ppl.title", n=len(rows)), _people_tabs(req, "work") + body)


# ---------------- Profil ----------------
def _mask(v):
    v = v or ""
    return v[:2] + "•" * max(0, len(v) - 4) + v[-2:] if len(v) > 4 else ("—" if not v else "••••")


def _kv(rows):
    return '<dl class="kvl">' + "".join(f'<dt>{k}</dt><dd>{v}</dd>' for k, v in rows) + "</dl>"


def _sec(title, note, body, extra="", cls=""):
    return (f'<section class="card psec {cls}"><div class="ch"><div><h2>{esc(title)}</h2>'
            + (f'<p class="muted small">{note}</p>' if note else "") + f'</div>{extra}</div>{body}</section>')


@route(r"/users/(?P<uid>\d+)")
def user_detail(req, uid):
    u = req.user
    uid = int(uid)
    x = db.q1("SELECT * FROM users WHERE id=?", (uid,))
    if not x:
        raise HTTPError(404)
    require(perms.can_view_user(u, uid) or (x["is_active"] and uid in _worker_ids()))
    founder = perms.founder_id() == uid
    ms = db.q("""SELECT d.*, m.is_primary, m.is_head FROM memberships m JOIN departments d ON d.id=m.department_id
                 WHERE m.user_id=? ORDER BY m.is_primary DESC, d.name""", (uid,))
    prim = ms[0] if ms else None
    act = _active_counts([uid]).get(uid, (0, 0))
    st, av = _avail(req, x, act)
    lv = fozil.level_of(x)
    lock = ui.icon("lock", 13)

    # Sarlavha kartasi
    pills = []
    if not founder:
        pills.append(f'<span class="pill rk">{fozil.icon(lv, 16)}{esc(fozil.NAMES[lv])}</span>')
    pills.append(f'<span class="pill">{esc(ui.person_rank(req, x))}</span>')
    st, note = status_note(req, x, act[0])
    pills.append(f'<span class="pill avl {st}"><i></i>{esc(t(req, "ppl." + st))} · <span class="muted">{esc(note)}</span></span>')
    if can_set_away(u, x):
        pills.append(f'<a class="small" href="{esc(link(req, "/users/%d?away=1#away" % uid))}">{esc(t(req, "st.change"))}</a>')
    btns = []
    if x["telegram"]:
        btns.append(f'<a class="btn ghost" href="https://t.me/{esc(x["telegram"])}" target="_blank" rel="noopener noreferrer">{ui.icon("send", 16)} Telegram</a>')
    if x["phone"]:
        btns.append(f'<a class="btn ghost" href="tel:{esc(x["phone"].replace(" ", ""))}">{ui.icon("phone", 16)} {esc(t(req, "fz.call"))}</a>')
    if u["id"] != uid and (perms.gives_tasks(u) or (prim and perms.can_manage_department(u, prim["id"]))):
        btns.append(f'<a class="btn ghost" href="{esc(link(req, "/tasks/new?assignee=%d" % uid))}">{esc(t(req, "fz.assign"))}</a>')
    if perms.can_edit_user(u, x):
        btns.append(f'<a class="btn" href="/users/{uid}/edit">{esc(t(req, "common.edit"))}</a>')
    sub = " · ".join(v for v in (x["profession"], prim["name"] if prim else "") if v)
    header = (f'<section class="card phero">{_avatar(req, x, prim["color"] if prim else None, "xl")}<div class="ph-main">'
              f'<h2>{esc(x["full_name"])}{_bday_badge(req, x)}</h2><p class="muted">{esc(sub)}</p><div class="pills">{"".join(pills)}</div></div>'
              f'<div class="ph-acts">{"".join(btns)}</div></section>')

    # About - hamma
    head_of = None
    if prim:
        h = db.q1("""SELECT u.id, u.full_name FROM memberships m JOIN users u ON u.id=m.user_id
                     WHERE m.department_id=? AND m.is_head=1 AND u.is_active=1 AND u.id!=? LIMIT 1""", (prim["id"], uid))
        head_of = h
    deps = " · ".join(esc(m["name"]) + (f' <span class="muted">({esc(t(req, "dept.primary"))})</span>' if m["is_primary"] else "") for m in ms) or "—"
    seats = ", ".join(r["name"] for r in db.q("SELECT name FROM seats WHERE owner_id=?", (uid,))) or t(req, "fz.none")
    about = [(esc(t(req, "ppl.profession")), esc(x["profession"] or "—")), (esc(t(req, "nav.departments")), deps),
             (esc(t(req, "fz.scope")), esc(ui.person_rank(req, x))),
             (esc(t(req, "fz.reports_to")), (f'<a href="{esc(link(req, "/users/%d" % head_of["id"]))}">{esc(head_of["full_name"])}</a>'
                                             if head_of else esc(t(req, "fz.founder") if not founder else "—"))),
             (esc(t(req, "user.seats")), esc(seats)), (esc(t(req, "ppl.birthday")), esc(_bday_text(req, x["birth_date"]) or "—")),
             ("Telegram", f'<a href="https://t.me/{esc(x["telegram"])}" target="_blank" rel="noopener noreferrer">@{esc(x["telegram"])}</a>' if x["telegram"] else "—"),
             (esc(t(req, "user.phone")), esc(x["phone"] or "—")), (esc(t(req, "user.email")), esc(x["email"]))]
    left = _sec(t(req, "fz.about"), esc(t(req, "fz.vis_all")), _kv(about))

    # Work - yuklama hammaga, natija: o'zi, boshlig'i, rahbariyat
    stats = perms.can_view_work_stats(u, uid)
    tiles = [(t(req, "fz.load"), str(act[0]), t(req, "fz.load_sub", n=act[1]), "")]
    if stats:
        d30 = db.q1("SELECT COUNT(*) c FROM tasks WHERE assignee_id=? AND approved_at >= date('now','-30 day')", (uid,))["c"]
        ot = db.q1("""SELECT COUNT(*) n, SUM(CASE WHEN substr(COALESCE(completed_at, approved_at),1,10) <= due_date THEN 1 ELSE 0 END) ok
                      FROM tasks WHERE assignee_id=? AND approved_at >= date('now','-90 day') AND due_date IS NOT NULL AND due_date!=''""", (uid,))
        wr = db.q1("""SELECT COUNT(*) c, MIN(t.completed_at) since FROM tasks t LEFT JOIN board_columns c ON c.id=t.column_id
                      WHERE t.assignee_id=? AND t.archived_at IS NULL AND t.approved_at IS NULL
                      AND (c.type IN ('completed','in_review') OR (t.column_id IS NULL AND t.status='review'))""", (uid,))
        from . import taskflow
        rel, rel_n = taskflow.reliability(uid)[:2]
        tiles += [(t(req, "rel.label"), f"{rel}%" if rel_n else "—", t(req, "fz.rel_sub", n=rel_n), ""),
                  (t(req, "fz.delivered30"), str(d30), "", ""),
                  (t(req, "fz.ontime90"), f'{ot["ok"] or 0} / {ot["n"]}', t(req, "fz.with_deadline"), ""),
                  (t(req, "fz.waiting"), str(wr["c"]), "", "warn" if wr["c"] else "")]
    tl = "".join(f'<div class="wtile {c}"><small>{esc(a)}</small><b>{esc(b)}</b>{f"<span>{esc(s)}</span>" if s else ""}</div>' for a, b, s, c in tiles)
    active = db.q("""SELECT * FROM tasks WHERE assignee_id=? AND archived_at IS NULL AND status!='done' ORDER BY
                     CASE WHEN due_date IS NULL OR due_date='' THEN 1 ELSE 0 END, due_date LIMIT 8""", (uid,))
    items = []
    for a in active:
        name = (f'<a href="{esc(link(req, "/tasks/%d" % a["id"]))}">{esc(a["title"])}</a>' if perms.can_view_task(u, a)
                else esc(t(req, "fz.hidden_task")))
        due = esc(t(req, "fz.due", d=a["due_date"])) if a["due_date"] else ""
        items.append(f'<li><span>{name}</span><small class="muted">{due}</small></li>')
    alist = "".join(items)
    work = f'<div class="wtiles">{tl}</div>' + (f'<h3 class="small-h">{esc(t(req, "fz.active_now"))}</h3><ul class="alist">{alist}</ul>' if alist else "")
    left += _sec(t(req, "fz.work"), esc(t(req, "fz.vis_work")), work,
                 f'<a class="small" href="{esc(link(req, "/users?tab=work"))}">{esc(t(req, "fz.open_work"))}</a>')

    # Rank path - hamma ko'radi, People team o'zgartiradi
    if not founder:
        left += _rank_card(req, u, x)

    # O'ng ustun: Pay, Private, HR, Access
    right = ""
    if perms.can_view_salary(u, uid):
        month = db.today()[:7]
        hl = db.q1(f"SELECT COALESCE(SUM(l.hours),0) h, COALESCE(SUM({db.LOG_COST}),0) c FROM timelogs l WHERE l.user_id=? AND substr(l.work_date,1,7)=?", (uid, month))
        pay = [(esc(t(req, "ppl.level")), esc(t(req, "lvl." + x["level"])) if x["level"] else "—")]
        if not x["salary_paid"]:
            pay.append((esc(t(req, "user.hourly_cost")), esc(t(req, "user.no_salary"))))
        else:
            pay.append((esc(t(req, "fz.salary")), esc(money(x["monthly_salary"])) + (f'<br><small class="muted">{esc(t(req, "user.salary_from", d=_dmy(x["salary_start"])))}</small>' if x["salary_start"] else "")))
        pay.append((esc(t(req, "fz.hours_month")), esc(hours(hl["h"]))))
        if hl["h"]:
            pay.append((esc(t(req, "fz.real_cost")), esc(money(hl["c"] / hl["h"]))))
        right += _sec(t(req, "fz.pay"), lock + esc(t(req, "fz.vis_pay")), _kv(pay))
    if perms.can_view_private(u, uid):
        reveal = req.query.get("reveal") == "1"
        if reveal:
            db.audit(u["id"], "User", uid, None, {"event": "private_viewed"})
        miss = f'<span class="warn-t">{esc(t(req, "fz.missing"))}</span>'
        priv = [(esc(t(req, "ppl.birth")), esc(_dmy(x["birth_date"]) or "—")),
                (esc(t(req, "ppl.passport")), (esc(x["passport"]) if reveal else esc(_mask(x["passport"]))) if x["passport"] else miss),
                (esc(t(req, "ppl.passport_file")), f'<a href="/users/{uid}/passport" target="_blank" rel="noopener">📄 {esc(t(req, "ppl.passport_file_view"))}</a>'
                 if x["passport_file"] else miss)]
        rv = "" if reveal or not (x["passport"] or x["pinfl"]) else f'<a class="small" href="{esc(link(req, "/users/%d?reveal=1" % uid))}">{esc(t(req, "fz.reveal"))}</a>'
        right += _sec(t(req, "ppl.sec.private"), lock + esc(t(req, "fz.vis_private")), _kv(priv) + f'<p class="muted small">{esc(t(req, "fz.masked_note"))}</p>', rv)
    if perms.can_view_hr_notes(u) and uid != u["id"]:
        notes = [(esc(t(req, "ppl." + k)), f'<div class="desc">{esc(x[k])}</div>') for k in ("hr_why", "hr_strengths", "hr_weaknesses", "hr_notes") if x[k]]
        body = _kv(notes) if notes else (f'<div class="empty-box">{esc(t(req, "fz.hr_empty"))}'
                                         + (f' <a href="/users/{uid}/edit#hr">{esc(t(req, "fz.hr_add"))}</a>' if perms.can_edit_user(u, x) else "") + "</div>")
        right += _sec(t(req, "ppl.sec.hr"), lock + esc(t(req, "ppl.hr_note")), body)
    if perms.is_ceo(u) or u["id"] == uid:
        tgc = db.q1("SELECT 1 FROM tg_links WHERE user_id=?", (uid,)) if db.q1("SELECT 1 FROM sqlite_master WHERE name='tg_links'") else None
        dev = db.q1("SELECT COUNT(*) c FROM devices WHERE user_id=?", (uid,))["c"] if db.q1("SELECT 1 FROM sqlite_master WHERE name='devices'") else 0
        acc = [(esc(t(req, "fz.account")), f'<b class="{"ok-t" if x["is_active"] else "warn-t"}">{esc(t(req, "common.active" if x["is_active"] else "common.inactive"))}</b>'),
               ("Telegram", esc(t(req, "fz.connected" if (tgc or x["telegram_chat_id"]) else "fz.not_connected"))),
               (esc(t(req, "ppl.devices")), str(dev)), (esc(t(req, "fz.admin_rights")), esc(t(req, "common.yes" if x["role"] == "admin" else "common.no")))]
        right += _sec(t(req, "fz.access"), esc(t(req, "fz.vis_access")), _kv(acc))
    away = _away_card(req, u, x) if req.query.get("away") == "1" and can_set_away(u, x) else ""
    crumbs = f'<nav class="crumbs"><a href="{esc(link(req, "/users"))}">{esc(t(req, "nav.users"))}</a> / {esc(x["full_name"])}</nav>'
    cols = f'<div class="pcols"><div>{left}</div><div>{right}</div></div>' if right else f'<div class="pcols one"><div>{left}</div></div>'
    return ui.layout(req, x["full_name"], crumbs + header + away + cols)


def _rank_card(req, u, x):
    lv = fozil.level_of(x)
    hist = fozil.history(x["id"])
    done_at = {h["to_rank"]: (h["decided_at"] or h["created_at"])[:10] for h in reversed(hist) if h["status"] == "approved"}
    tiles = []
    for k, name in fozil.NAMES.items():
        if k < lv:
            cls, sub = "past", _dmy(done_at.get(k)) or ""
        elif k == lv:
            cls, sub = "now", (t(req, "fz.since", d=_dmy(x["fozil_since"])) if x["fozil_since"] else "")
        elif k == lv + 1:
            cls, sub = "next", t(req, "fz.next")
        else:
            cls, sub = "future", ""
        label = name + (f' · {t(req, "fz.now")}' if k == lv else "")
        tiles.append(f'<div class="rtile {cls}">{fozil.icon(k, 34)}<b>{esc(label)}</b><small>{esc(sub)}</small></div>')
    info = []
    last = next((h for h in hist if h["status"] == "approved"), None)
    if last:
        ev = ", ".join(f'<a href="{esc(link(req, "/tasks/" + i))}">#{esc(i)}</a>' for i in (last["evidence"] or "").split(",") if i)
        info.append(f'<p><b>{esc(t(req, "fz.last", a=fozil.NAMES[last["from_rank"]], b=fozil.NAMES[last["to_rank"]]))}</b><br>'
                    f'<span class="muted">{esc(_dmy((last["decided_at"] or last["created_at"])[:10]))} · {esc(last["pname"] or "—")} · '
                    f'{esc(t(req, "fz.reason"))}: {esc(last["reason"])}{" · " + esc(t(req, "fz.evidence")) + ": " + ev if ev else ""}</span></p>')
    if lv < 5:
        info.append(f'<p><b>{esc(t(req, "fz.to_reach", n=fozil.NAMES[lv + 1]))}</b><br><span class="muted">{esc(t(req, "fz.crit." + str(lv + 1)))}</span></p>')
    pend = fozil.pending(x["id"])
    if pend:
        dec = ""
        if fozil.can_approve(u):
            dec = (f'<form method="post" action="{esc(link(req, "/users/%d/rank/%d" % (x["id"], pend["id"])))}" class="inline-acts">{ui.csrf_input(req)}'
                   f'<button class="btn sm ok" name="decision" value="approve">✔ {esc(t(req, "fz.approve"))}</button>'
                   f'<button class="btn sm ghost danger" name="decision" value="reject">{esc(t(req, "fz.reject"))}</button></form>')
        info.append(f'<div class="pend"><b>⏳ {esc(t(req, "fz.pending", n=fozil.NAMES[pend["to_rank"]]))}</b>'
                    f'<span class="muted">{esc(pend["reason"])}</span>{dec}</div>')
    form = ""
    if fozil.can_change(u, x) and not pend:
        if req.query.get("rank") == "1":
            done = db.q("SELECT id, title FROM tasks WHERE assignee_id=? AND approved_at IS NOT NULL ORDER BY approved_at DESC LIMIT 20", (x["id"],))
            opts = ui.opt_list([(str(k), f"{k} · {n}") for k, n in fozil.NAMES.items()], str(min(5, lv + 1)))
            ev = "".join(f'<label class="chk"><input type="checkbox" name="evidence" value="{d["id"]}"> #{d["id"]} {esc(d["title"])}</label>' for d in done) \
                or f'<p class="muted small">{esc(t(req, "fz.no_evidence"))}</p>'
            form = (f'<form method="post" action="{esc(link(req, "/users/%d/rank" % x["id"]))}" class="form rank-form" id="rank">{ui.csrf_input(req)}'
                    + ui.field(t(req, "fz.new_rank"), f'<select name="to">{opts}</select>', t(req, "fz.founder_note"))
                    + ui.field(t(req, "fz.reason"), '<input name="reason" required minlength="10" maxlength="300">')
                    + f'<fieldset class="ev"><legend>{esc(t(req, "fz.evidence"))}</legend>{ev}</fieldset>'
                    + f'<button class="btn">{esc(t(req, "common.save"))}</button></form>')
    extra = (f'<a class="small" href="{esc(link(req, "/users/%d?rank=1#rank" % x["id"]))}">{esc(t(req, "fz.change"))}</a>'
             if fozil.can_change(u, x) and not pend and req.query.get("rank") != "1" else "")
    return _sec(t(req, "fz.path"), esc(t(req, "fz.vis_rank")),
                f'<div class="rtiles">{"".join(tiles)}</div><div class="rinfo">{"".join(info)}</div>{form}', extra)


@route(r"/users/(?P<uid>\d+)/rank", methods=("POST",))
def user_rank(req, uid):
    u = req.user
    x = db.q1("SELECT * FROM users WHERE id=?", (int(uid),))
    if not x:
        raise HTTPError(404)
    require(fozil.can_change(u, x) and not fozil.pending(x["id"]))
    to = safe_int(req.f("to"))
    reason = " ".join(req.f("reason").split())[:300]
    valid = {r["id"] for r in db.q("SELECT id FROM tasks WHERE assignee_id=? AND approved_at IS NOT NULL", (x["id"],))}
    ev = [i for i in (safe_int(v) for v in req.form_multi.get("evidence", [])) if i in valid]
    if to not in fozil.NAMES or to == fozil.level_of(x) or len(reason) < 10 or not ev:
        raise Redirect(link(req, f"/users/{x['id']}?rank=1&err=fz.err_form#rank"))
    _, status = fozil.propose(u, x, to, reason, ev)
    if status == "pending":
        f = perms.founder_id()
        if f:
            from .i18n import t as tt
            from .views_work import _lang
            db.notify(f, tt(_lang(f), "fz.notif_pending", n=x["full_name"], r=fozil.NAMES[to]), f"/users/{x['id']}#rank")
    else:
        db.notify(x["id"], t(req, "fz.notif_changed", r=fozil.NAMES[to]), f"/users/{x['id']}")
    raise Redirect(link(req, f"/users/{x['id']}?ok=" + ("fz.sent" if status == "pending" else "common.saved")))


@route(r"/users/(?P<uid>\d+)/rank/(?P<hid>\d+)", methods=("POST",))
def user_rank_decide(req, uid, hid):
    u = req.user
    require(fozil.can_approve(u))
    h = fozil.decide(u, int(hid), req.f("decision") == "approve")
    if not h or h["user_id"] != int(uid):
        raise HTTPError(404)
    if req.f("decision") == "approve":
        db.notify(h["user_id"], t(req, "fz.notif_changed", r=fozil.NAMES[h["to_rank"]]), f"/users/{h['user_id']}")
    raise Redirect(link(req, f"/users/{uid}?ok=common.saved"))


def _away_card(req, u, x):
    cur = x["status_override"] if x["status_override"] in STATUSES else ("away" if is_away(x) else "")
    radios = "".join(
        f'<label class="st-opt {k or "auto"}"><input type="radio" name="status" value="{k}"{" checked" if cur == k else ""}>'
        f'<span><b>{esc(t(req, "st.auto" if not k else "ppl." + k))}</b><small>{esc(t(req, "st.h_" + (k or "auto")))}</small></span></label>'
        for k in ("",) + STATUSES)
    return (f'<section class="card" id="away"><h2>{esc(t(req, "st.title"))}</h2><p class="muted small">{esc(t(req, "st.who"))}</p>'
            f'<form method="post" action="{esc(link(req, "/users/%d/away" % x["id"]))}" class="form">{ui.csrf_input(req)}'
            f'<div class="st-opts">{radios}</div><div class="g2">'
            + ui.field(t(req, "st.note"), f'<input name="note" maxlength="120" value="{esc(x["status_note"] or "")}" placeholder="{esc(t(req, "st.note_ph"))}">',
                       t(req, "st.note_hint"))
            + ui.field(t(req, "away.until_l"), f'<input type="date" name="until" min="{db.today()}" value="{esc(x["away_until"] or "")}">',
                       t(req, "st.until_hint"))
            + f'</div><button class="btn">{esc(t(req, "common.save"))}</button></form></section>')


@route(r"/users/(?P<uid>\d+)/away", methods=("POST",))
def user_away(req, uid):
    u = req.user
    x = db.q1("SELECT * FROM users WHERE id=?", (int(uid),))
    if not x:
        raise HTTPError(404)
    require(can_set_away(u, x))
    st = req.f("status")
    if req.f("clear"):
        st = ""
    until = req.f("until") or None
    if st not in ("",) + STATUSES or (until and (not valid_date(until) or until < db.today())):
        raise Redirect(link(req, f"/users/{x['id']}?away=1&err=err.date#away"))
    note = " ".join(req.f("note").split())[:120] if st else ""
    db.ex("UPDATE users SET status_override=?, status_note=?, away_until=?, away_reason='' WHERE id=?",
          (st, note, until if st == "away" else None, x["id"]))
    db.audit(u["id"], "User", x["id"], None, {"status": st, "away_until": until})
    raise Redirect(link(req, f"/users/{x['id']}?ok=common.saved"))
