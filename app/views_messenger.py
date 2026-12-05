"""Messenger: "Biz haqimizda" bloki va 3 tab - Bo'limlar (yopiq kanal, ariza), Kengash (asoschi + rank I-II), Leadlar (rank III va jamoasi).
Xodim haqida fikr o'sha bo'lim boshlig'iga boradi; istalgan hamkasbga shaxsiy xabar; asoschiga SOS. Anonim yuborish yo'q.

Kim ko'radi:
  dept    - o'sha bo'lim boshlig'i(lari), rahbariyat va admin
  message - faqat qabul qiluvchi rahbar
  sos     - faqat asoschi
  Fikr kim haqida yozilgan bo'lsa, o'sha xodim uni KO'RMAYDI. Anonim fikrda muallif bazaga ham yozilmaydi."""
from datetime import timedelta

from . import db, perms, ui, dept_cards
from .i18n import t
from .perms import require
from .web import HTTPError, Redirect, esc, link, qs, route, safe_url



def _lang(user_id):
    r = db.q1("SELECT lang FROM users WHERE id=?", (user_id,))
    return (r["lang"] if r else None) or "uz"


def founder():
    email = (db.setting("founder_email", "") or "").strip().lower()
    if not email:
        return None
    return db.q1("SELECT * FROM users WHERE lower(email)=? AND is_active=1", (email,))


def _people_of_rank(ranks):
    rows = db.q(f"""SELECT u.*, d.name dname, d.color dcolor, d.code dcode FROM users u
                    LEFT JOIN memberships m ON m.user_id=u.id AND m.is_primary=1
                    LEFT JOIN departments d ON d.id=m.department_id
                    WHERE u.is_active=1 AND u.role!='admin' AND u.rank IN ({",".join(str(int(r)) for r in ranks)})
                    ORDER BY u.rank, d.name, u.full_name""")
    return rows


def _officers(u):
    """Chief Officer'lar (rank III), asoschidan tashqari."""
    f = founder()
    return [r for r in _people_of_rank((3,)) if not f or r["id"] != f["id"]]


def _leads():
    """Chief bo'lmaganda ularning o'rniga: Bo'lim menejerlari (rank IV)."""
    return _people_of_rank((4,))


def _person_ccard(req, u, o):
    """Chief / menejer kartasi - bo'lim kartalari uslubida, faqat rasm dumaloq; kishining barcha bo'limlari yoziladi."""
    deps = db.q("""SELECT d.* FROM memberships m JOIN departments d ON d.id=m.department_id
                   WHERE m.user_id=? AND d.is_active=1 ORDER BY m.is_primary DESC, d.name""", (o["id"],))
    color = deps[0]["color"] if deps else "var(--accent)"
    chips = []
    for d in deps:
        _, ident = dept_cards.card(d["code"] or "", req.lang)
        idn = f' <span class="muted">· {esc(ident)}</span>' if ident and ident != d["name"] else ""
        chips.append(f'<span class="pdep"><i style="background:{esc(d["color"])}"></i>{esc(d["name"])}{idn}</span>')
    title = o["profession"] or t(req, "fb.title.chief")
    write = ("" if o["id"] == u["id"] else
             f'<a class="btn" href="{esc(link(req, "/messenger/to/%d" % o["id"]))}">✍ {esc(t(req, "fb.write"))}</a>')
    return (f'<article class="ccard pcard" style="--c:{esc(color)}"><a class="ccard-link" href="{esc(link(req, "/users/%d" % o["id"]))}">'
            f'<div class="ml pml">{_person_av(o, color)}</div><h3>{esc(o["full_name"])}</h3><small class="ccard-id">{esc(title)}</small></a>'
            f'<div class="pdeps">{"".join(chips) or "—"}</div>'
            f'<div class="ccard-acts">{write}<a class="btn ghost" href="{esc(link(req, "/users/%d" % o["id"]))}">👤 {esc(t(req, "user.profile"))}</a></div></article>')


def _venture_cards(req, u, dept):
    """M Venture bo'limi ichidagi venturelar (MultiTalk, Falco...) - har biri o'z nomi, menejeri va jamoasi bilan."""
    from . import views_work as vw
    out = []
    for v in vw.dept_ventures(dept["id"]):
        mgrs = vw.venture_members(v["id"], managers_only=True)
        nmem = db.q1("""SELECT COUNT(*) c FROM venture_members vm JOIN users x ON x.id=vm.user_id
                        WHERE vm.venture_id=? AND x.is_active=1""", (v["id"],))["c"]
        color = dept["color"] or "var(--accent)"
        _vls = vw.venture_logo_src(v)
        if _vls:
            logo = f'<img src="{esc(_vls)}" alt="{esc(v["name"])}">'
        else:
            logo = f'<b class="ml-word" style="--c:{esc(color)}">{esc(v["name"])}</b>'
        inner = (f'<div class="ml">{logo}</div><h3>{esc(v["name"])}</h3>'
                 f'<small class="ccard-id">{esc(dept["name"])} · {esc(t(req, "venture.venture"))}</small>')
        head = (f'<a class="ccard-link" href="{esc(link(req, "/ventures/%d" % v["id"]))}">{inner}</a>'
                if perms.can_view_venture(u, v) else f'<div class="ccard-link">{inner}</div>')
        info = esc(t(req, "fb.members", n=nmem))
        if mgrs:
            info += ' · ' + esc(t(req, "venture.manager")) + ': ' + esc(", ".join(m["full_name"] for m in mgrs))
        acts = ""
        if mgrs and mgrs[0]["id"] != u["id"]:
            acts += f'<a class="btn" href="{esc(link(req, "/messenger/to/%d" % mgrs[0]["id"]))}">✍ {esc(t(req, "fb.write"))}</a>'
        acts += f'<a class="btn ghost" href="{esc(link(req, "/requests/new?" + qs(to=dept["id"], venture=v["id"])))}">📨 {esc(t(req, "fb.send_request"))}</a>'
        desc = v["description"] or ""
        out.append(f'<article class="ccard vcard" style="--c:{esc(color)}">{head}'
                   f'<p class="clamp" title="{esc(desc)}">{esc(desc)}</p><small>{info}</small>'
                   f'<div class="ccard-acts">{acts}</div></article>')
    return "".join(out)


def _by_dept(o):
    code = o["dcode"] or ""
    return (dept_cards.ORDER.index(code) if code in dept_cards.ORDER else 50, o["dname"] or "", o["full_name"])


def _leader_head(req, o):
    """Karta sarlavhasi: rangli nuqta + bo'lim nomi (Karvon) + rasmiy nomi (M Sales)."""
    if not o["dname"]:
        return ""
    _, ident = dept_cards.card(o["dcode"] or "", req.lang)
    first = ident if ident and ident != o["dname"] else o["dname"]
    second = o["dname"] if first != o["dname"] else ""
    return (f'<div class="lhead"><i style="background:{esc(o["dcolor"] or "var(--accent)")}"></i><b>{esc(first)}</b>'
            f'{f"<small>{esc(second)}</small>" if second else ""}</div>')


def _leader_card(req, u, o):
    color = o["dcolor"] or "var(--accent)"
    write = "" if o["id"] == u["id"] else f'<a class="btn ghost wide" href="{esc(link(req, "/messenger/to/%d" % o["id"]))}">{esc(t(req, "fb.write"))}</a>'
    return (f'<article class="lcard">{_leader_head(req, o)}<div class="lperson">{_person_av(o, color)}<div class="lm-who">'
            f'<b>{esc(o["full_name"])}</b><small>{esc(o["profession"] or t(req, "fb.title.chief"))}</small></div></div>{write}</article>')


def _avatar(name, color=None, size=""):
    st = f' style="background:{esc(color)};color:{ui.on_accent(color)}"' if color else ""
    return f'<div class="av {size}"{st}>{esc((name or "?")[:1])}</div>'


def _sent_badge(req, s):
    return f'<span class="badge fb-{esc(s)}">{esc(t(req, "fb.s." + s))}</span>'


def _kind_label(req, f):
    return t(req, "fb.kind." + f["kind"])


def _subnav(req, active):
    u = req.user
    items = [("/messenger", "fb.tab.write"), ("/requests", "nav.requests", ui.requests_pending(u))]
    if perms.receives_feedback(u):
        n = perms.feedback_unread(u)
        items.append(("/messenger/inbox", "fb.inbox", n))
    items.append(("/messenger/sent", "fb.sent"))
    out = []
    for it in items:
        href, key = it[0], it[1]
        badge = f' <b class="nb">{it[2]}</b>' if len(it) > 2 and it[2] else ""
        out.append(f'<a class="{"on" if href == active else ""}" href="{esc(link(req, href))}">{esc(t(req, key))}{badge}</a>')
    return f'<div class="tabs">{"".join(out)}</div>'


# =====================================================================
#  ASOSIY SAHIFA: asoschi + bo'limlar / rahbarlar
# =====================================================================
def _founder_block(req, u, join_btn):
    """Asoschi kartasi: rasm chapda, ma'lumot o'ngda; pastda "Asoschi eshigi ochiq" va "Asoschiga yozish"."""
    f = founder()
    if not f:
        return ""
    F = dept_cards.founder_text(req.lang)
    door = ""
    if f["id"] != u["id"]:
        door = (f'<div class="fc-door"><div class="fc-door-ic" aria-hidden="true"><svg width="22" height="22" viewBox="0 0 24 24" fill="none" '
                f'stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M3 21h18"/><path d="M6 21V4h9v17"/>'
                f'<path d="M15 6l4 1.5V21"/><circle cx="12" cy="13" r=".9" fill="currentColor"/></svg></div>'
                f'<div class="fc-door-t"><b>{esc(t(req, "fw.door_h"))}</b><p>{esc(t(req, "fw.door_p"))}</p></div>'
                f'<a class="fc-write" href="{esc(link(req, "/messenger/to/%d" % f["id"]))}">{esc(t(req, "fw.write"))}<span aria-hidden="true">→</span></a></div>')
    return (f'<article class="fcard"><div class="fc-main"><div class="fc-av">{_person_av(f, "var(--accent)")}</div>'
            f'<div class="fc-txt"><small class="fc-kicker">{esc(F["kicker"])}</small><h2>{esc(f["full_name"])}</h2>'
            f'<p class="fc-bio">{esc(F["bio"])}</p>'
            f'<blockquote class="fc-why"><b>{esc(F["why_l"])}</b><p>«{esc(F["why"])}»</p></blockquote></div></div>'
            f'{door}</article>')


def _sees_council(u):
    """Council kartasi va sahifasi: faqat asoschi va rank I rahbariyat (CEO/COO)."""
    return _rank1(u)


def _rank1(u):
    from . import perms_v2
    return perms_v2.rank(u) == 1


def _inner_card(req, F):
    url = safe_url(db.setting("company_channel_url", ""))
    btn = (f'<a class="btn" href="{esc(url)}" target="_blank" rel="noopener noreferrer">{esc(t(req, "fb.inner_join"))} ↗</a>' if url
           else f'<span class="btn ghost disabled" aria-disabled="true">{esc(t(req, "fb.no_channel"))}</span>')
    return (f'<aside class="chero-side"><div class="inner-card"><div class="inner-ic" aria-hidden="true">◎</div>'
            f'<small class="chero-kicker">{esc(t(req, "fb.inner_kicker"))}</small><h3>{esc(F["inner"])}</h3>'
            f'<p>{esc(t(req, "fb.inner_text"))}</p>{btn}</div></aside>')


@route("/messenger")
def messenger(req):
    """Tepada - kompaniya haqida (logo chapda, ma'lumot o'ngda). Pastda 3 tab: Bo'limlar | Rahbariyat | Bo'lim rahbarlari."""
    u = req.user
    tab = req.query.get("tab") if req.query.get("tab") in ("officers", "managers") else "departments"

    def join_btn(url, key, label=None):
        url = safe_url(url)
        if not url:
            return f'<span class="btn ghost disabled" aria-disabled="true">{esc(t(req, "fb.no_channel"))}</span>'
        return f'<a class="btn" href="{esc(url)}" target="_blank" rel="noopener noreferrer">{esc(label or t(req, key))} ↗</a>'

    company = db.setting("company_name", "M Company")
    A = dept_cards.about(req.lang)
    how = "".join(f"<li>{esc(x)}</li>" for x in A["how"])
    hero = (f'<section class="chero"><div class="chero-logo"><img src="/static/logos/company.png" alt="{esc(company)}"></div>'
            f'<div class="chero-txt"><small class="chero-kicker">{esc(A["kicker"])}</small><h2>{esc(company)}</h2>'
            f'<p class="chero-tag">{esc(A["tagline"])}</p><p>{esc(A["intro"])}</p>'
            f'<p><b>{esc(A["mission_l"])}:</b> {esc(A["mission"])}</p>'
            f'<div class="chero-how"><b>{esc(A["how_l"])}</b><ul>{how}</ul></div>'
            f'<p><b>{esc(A["milestone_l"])}:</b> {esc(A["milestone"])}</p>'
            f'<div class="chero-act">{join_btn(db.setting("general_channel_url", ""), None, A["channel"])}</div></div>'
            + _inner_card(req, dept_cards.founder_text(req.lang)) + '</section>')
    hero += _founder_block(req, u, join_btn)
    officers = _officers(u)
    # Ikkinchi tab doim "Leaders": Chief Officer'lar bo'lsa - ular, bo'lmasa - bo'lim menejerlari o'rniga chiqadi
    tabs = [("departments", "fb.tab.departments"), ("officers", "fb.tab.chief")]
    if tab == "managers":
        tab = "officers"
    seg = '<div class="seg mseg">' + "".join(
        f'<a class="{"on" if tab == k else ""}" data-tab="{k}" href="{esc(link(req, "/messenger" + ("?tab=" + k if k != "departments" else "")))}">{esc(t(req, key))}</a>'
        for k, key in tabs) + "</div>"

    def render_tab(tab):
        if tab == "departments":
            cards = []
            for d in sorted(db.q("SELECT * FROM departments WHERE is_active=1 AND is_hidden=0"), key=dept_cards.sort_key):
                n = db.q1("""SELECT COUNT(*) c FROM memberships m JOIN users x ON x.id=m.user_id
                             WHERE m.department_id=? AND x.is_active=1""", (d["id"],))["c"]
                if not dept_cards.listed(d, n) or (d["code"] == "office" and not _sees_council(u)):
                    continue
                logo = ui.logo_img(d["logo"], d["name"], d["name"]) if d["logo"] and ui.logo_exists(d["logo"]) else \
                    f'<b class="ml-word" style="--c:{esc(d["color"])}">{esc(d["name"])}</b>'
                page = esc(link(req, "/messenger/dept/%d" % d["id"]))
                cd, ident = dept_cards.card(d["code"], req.lang)
                desc = cd["purpose"] if cd else (d["description"] or "")
                idn = f'<small class="ccard-id">{esc(ident)}</small>' if ident and ident != d["name"] else ""
                # Avval kanal, keyin ariza
                cards.append(f'<article class="ccard" style="--c:{esc(d["color"])}"><a class="ccard-link" href="{page}"><div class="ml"{_box(d["code"])}>{logo}</div>'
                             f'<h3>{esc(d["name"])}</h3>{idn}</a><p class="clamp" title="{esc(desc)}">{esc(desc)}</p>'
                             f'<small>{esc(t(req, "fb.members", n=n))}</small>'
                             f'<div class="ccard-acts">{join_btn(d["channel_url"], "fb.join_channel")}'
                             f'<a class="btn ghost" href="{esc(link(req, "/requests/new?" + qs(to=d["id"])))}">📨 {esc(t(req, "fb.send_request"))}</a></div></article>')
                # M Venture bo'limi ichidagi venturelar (MultiTalk...) - o'z nomi bilan qo'shimcha kartalar.
                # Faqat M Venture (code 'venture'); Falco alohida bo'lim bo'lib qoladi.
                if d["code"] == "venture":
                    cards.append(_venture_cards(req, u, d))
            body = f'<div class="mgrid cgrid">{"".join(cards)}</div>'
        else:
            people = sorted(officers, key=_by_dept) if officers else sorted(_leads(), key=_by_dept)
            note = ""
            cards = "".join(_person_ccard(req, u, o) for o in people)
            body = note + (f'<div class="mgrid cgrid">{cards}</div>' if cards else ui.empty(req))
        return body

    body = "".join(f'<div class="mpanel" data-tab="{k}"{"" if k == tab else " hidden"}>{render_tab(k)}</div>'
                   for k, _ in tabs)
    return ui.layout(req, t(req, "nav.messenger"), _subnav(req, "/messenger") + hero + seg + body)


# =====================================================================
#  YUBORISH
# =====================================================================
def _save(req, kind, body, sentiment, anon, department_id=None, about_id=None, recipient_id=None):
    """Anonim yuborish olib tashlangan: muallif har doim saqlanadi (eski anonim yozuvlar o'z holicha qoladi)."""
    anon = False
    u = req.user
    fid = db.ex("""INSERT INTO feedback(kind, author_id, department_id, about_user_id, recipient_id, sentiment, body, is_anonymous, created_at)
                   VALUES (?,?,?,?,?,?,?,?,?)""",
                (kind, None if anon else u["id"], department_id, about_id, recipient_id, sentiment, body, 1 if anon else 0, db.now()))
    # Anonim bo'lsa auditda ham muallif ko'rinmaydi
    db.audit(None if anon else u["id"], "Feedback", fid, None, {"kind": kind, "department_id": department_id,
                                                                 "about_user_id": about_id, "recipient_id": recipient_id,
                                                                 "sentiment": sentiment, "anonymous": bool(anon)})
    who = None if anon else u["full_name"]
    if kind == "dept":
        d = db.q1("SELECT name FROM departments WHERE id=?", (department_id,))
        emp = db.q1("SELECT full_name FROM users WHERE id=?", (about_id,))
        targets = {r["user_id"] for r in db.q("""SELECT m.user_id FROM memberships m JOIN users x ON x.id=m.user_id
                                                 WHERE m.department_id=? AND m.is_head=1 AND x.is_active=1""", (department_id,))}
        if not targets:  # boshliq yo'q bo'lsa - admin(lar)ga
            targets = {r["id"] for r in db.q("SELECT id FROM users WHERE role='admin' AND is_active=1")}
        targets.discard(about_id)
        for rid in targets - {u["id"]}:
            lg = _lang(rid)
            db.notify(rid, t(lg, "notif.fb_dept_new", emp=emp["full_name"], dept=d["name"],
                             name=who or t(lg, "fb.anonymous")), f"/messenger/{fid}")
    elif recipient_id != u["id"]:
        lg = _lang(recipient_id)
        db.notify(recipient_id, t(lg, "notif.fb_" + kind, name=who or t(lg, "fb.anonymous")), f"/messenger/{fid}")
    if kind == "sos":
        for rid in {r["id"] for r in db.q("SELECT id FROM users WHERE role='executive' AND is_active=1")} - {u["id"], recipient_id}:
            lg = _lang(rid)
            db.notify(rid, t(lg, "notif.fb_sos", name=who or t(lg, "fb.anonymous")), f"/messenger/{fid}")
    return fid


def _box(code):
    """Logo qutisi o'z rangida bo'ladigan bo'limlar (Falco)."""
    bg = dept_cards.DARK_BOX.get(code)
    return f' style="background:{bg}"' if bg else ""


def _person_av(x, color):
    from . import files
    if x["avatar"] and files.avatar_ok(x["avatar"]):
        return f'<img class="pav lg" src="/users/{x["id"]}/avatar?v={esc(x["avatar"][:8])}" alt="" loading="lazy">'
    ini = "".join(p[:1] for p in x["full_name"].split()[:2]).upper() or "?"
    return f'<span class="pav ini lg" style="--c:{esc(color)}">{esc(ini)}</span>'


@route(r"/messenger/dept/(?P<did>\d+)", methods=("GET", "POST"))
def feedback_dept(req, did):
    """Bo'lim sahifasi (Messenger): bo'lim haqida, yopiq kanalga qo'shilish, xodimlarga yozish va boshliqqa fikr."""
    u = req.user
    d = db.q1("SELECT * FROM departments WHERE id=? AND is_active=1", (int(did),))
    if not d or (d["code"] == "office" and not _sees_council(u)):
        raise HTTPError(404)
    people = db.q("""SELECT DISTINCT x.id, x.full_name || CASE WHEN m.is_head=1 THEN ' (' || ? || ')' ELSE '' END name
                     FROM memberships m JOIN users x ON x.id=m.user_id
                     WHERE m.department_id=? AND x.is_active=1 AND x.id!=? ORDER BY m.is_head DESC, x.full_name""",
                  (t(req, "role.head"), d["id"], u["id"]))
    err = ""
    vals = {"about": req.query.get("about", ""), "body": "", "anon": False}
    if req.method == "POST":
        vals = {"about": req.fi("about"), "body": req.f("body"), "anon": False}
        if vals["about"] not in {p["id"] for p in people}:
            err = t(req, "fb.err_person")
        elif not (5 <= len(vals["body"]) <= 5000):
            err = t(req, "fb.err_body")
        else:
            _save(req, "dept", vals["body"], None, vals["anon"], department_id=d["id"], about_id=vals["about"])
            raise Redirect(link(req, "/messenger/dept/%d?ok=fb.sent_ok" % d["id"]))
    # Bo'lim haqida + kanal
    channel = safe_url(d["channel_url"])
    join = (f'<a class="btn" href="{esc(channel)}" target="_blank" rel="noopener noreferrer">{esc(t(req, "fb.join_channel"))} ↗</a>' if channel
            else f'<span class="btn ghost disabled" aria-disabled="true">{esc(t(req, "fb.no_channel"))}</span>')
    members = db.q("""SELECT x.*, m.is_head FROM memberships m JOIN users x ON x.id=m.user_id
                      WHERE m.department_id=? AND x.is_active=1 ORDER BY m.is_head DESC, x.full_name""", (d["id"],))
    cd, ident = dept_cards.card(d["code"], req.lang)
    desc = cd["purpose"] if cd else (d["description"] or "")
    idn = f' <small class="ccard-id">· {esc(ident)}</small>' if ident and ident != d["name"] else ""
    mlogo = ui.logo_img(d["logo"], d["name"], d["name"]) if d["logo"] and ui.logo_exists(d["logo"]) else \
        f'<b class="ml-word" style="--c:{esc(d["color"])}">{esc(d["name"])}</b>'
    head = (f'<section class="dhero" style="--c:{esc(d["color"])}"><div class="ml">{mlogo}</div>'
            f'<div class="dh-txt"><h2>{esc(d["name"])}{idn}</h2><p>{esc(desc)}</p>'
            f'<small class="muted">{esc(t(req, "fb.members", n=len(members)))}</small></div><div class="dh-act">{join}</div></section>')
    # Xodimlar: har biriga to'g'ridan-to'g'ri yozish
    cards = []
    for x in members:
        role = t(req, "role.head") if x["is_head"] else (x["profession"] or t(req, "role.member"))
        btn = "" if x["id"] == u["id"] else \
            f'<a class="btn sm" href="{esc(link(req, "/messenger/to/%d" % x["id"]))}">{esc(t(req, "fb.write"))}</a>'
        cards.append(f'<article class="pcard2">{_person_av(x, d["color"])}<b>{esc(x["full_name"])}</b>'
                     f'<small class="muted">{esc(role)}</small>{btn}</article>')
    people_html = ui.card(t(req, "fb.people_here"), f'<div class="pgrid2">{"".join(cards)}</div>' if cards else ui.empty(req, "fb.no_people"))
    # Boshliqqa xodim haqida fikr (yopiladigan blok)
    if people:
        form = f"""<form method="post" class="form">{ui.csrf_input(req)}
{f'<div class="flash err">{esc(err)}</div>' if err else ''}
<p class="muted">{esc(t(req, "fb.goes_to_head"))}</p>
{ui.field(t(req, "fb.about"), f'<select name="about" required>{ui.options(people, vals["about"], empty="—")}</select>')}
{ui.field(t(req, "fb.body"), f'<textarea name="body" rows="5" required minlength="5" maxlength="5000">{esc(vals["body"])}</textarea>', t(req, "fb.body_hint"))}
<button class="btn">{esc(t(req, "fb.send"))}</button></form>"""
        fb = (f'<details class="card fb-box"{" open" if err else ""}><summary><b>{esc(t(req, "fb.to_head_title"))}</b>'
              f'<small class="muted">{esc(t(req, "fb.to_head_hint"))}</small></summary>{form}</details>')
    else:
        fb = ""
    back = f'<a class="btn ghost" href="{esc(link(req, "/messenger"))}">← {esc(t(req, "nav.messenger"))}</a>'
    full = ""
    if cd:
        L = dept_cards.labels(req.lang)
        lst = lambda xs: "<ul>" + "".join(f"<li>{esc(x)}</li>" for x in xs) + "</ul>"
        full = (f'<section class="card dcard" style="--c:{esc(d["color"])}">'
                f'<div class="dc-cols"><div><h3>{esc(L["function"])}</h3>{lst(cd["function"])}</div>'
                f'<div><h3>{esc(L["duties"])}</h3>{lst(cd["duties"])}</div></div>'
                f'<div class="dc-goal"><b>{esc(L["goal"])}:</b> {esc(cd["goal"])}</div>'
                f'<p class="dc-win"><b>{esc(L["success"])}</b> {esc(cd["success"])}</p></section>')
    return ui.layout(req, d["name"], head + full + people_html + fb, back)


FW_TOPICS = ("fw.t0", "fw.t1", "fw.t2", "fw.t3", "fw.t4", "fw.t5")
FW_RAISED = ("fw.r0", "fw.r1", "fw.r2")


def _founder_write(req, f, vals, err):
    """Asoschiga yozish varag'i: mavzu, rahbar bilan gaplashganmi, matn, SOS tugmasi."""
    av = _person_av(f, "var(--accent)")
    chips = lambda name, keys, cur: "".join(
        f'<label class="fw-chip"><input type="radio" name="{name}" value="{i}"{" checked" if cur == i else ""}><span>{esc(t(req, k))}</span></label>'
        for i, k in enumerate(keys))
    return f"""<form method="post" class="fw-sheet" action="{esc(link(req, "/messenger/to/%d" % f["id"]))}">{ui.csrf_input(req)}
<div class="fw-head"><div class="fw-av">{av}</div><div class="fw-ht"><h2>{esc(t(req, "fw.write"))}</h2>
<small>{esc(t(req, "fw.only", name=f["full_name"].split()[0]))}</small></div>
<a class="fw-x" href="{esc(link(req, "/messenger"))}" aria-label="{esc(t(req, "fw.cancel"))}">×</a></div>
{f'<div class="flash err">{esc(err)}</div>' if err else ''}
<div class="fw-q"><b>{esc(t(req, "fw.topic_q"))}</b><div class="fw-chips">{chips("topic", FW_TOPICS, vals["topic"])}</div></div>
<div class="fw-q fw-raised"><b>{esc(t(req, "fw.raised_q"))}</b><div class="fw-chips">{chips("raised", FW_RAISED, vals["raised"])}</div>
<div class="fw-note">{esc(t(req, "fw.notyet"))}</div></div>
<label class="fw-q"><b>{esc(t(req, "fw.what_q"))}</b>
<textarea name="body" rows="4" required minlength="5" maxlength="5000" placeholder="{esc(t(req, "fw.what_ph"))}">{esc(vals["body"])}</textarea></label>
<label class="fw-sos"><input type="checkbox" name="sos" value="1"{" checked" if vals["sos"] else ""}><span class="fw-sw" aria-hidden="true"><i></i></span>
<span class="fw-sos-t"><b>{esc(t(req, "fw.sos_h"))}</b><small>{esc(t(req, "fw.sos_p"))}</small></span></label>
<div class="fw-acts"><a class="fw-cancel" href="{esc(link(req, "/messenger"))}">{esc(t(req, "fw.cancel"))}</a>
<button class="fw-send"><span class="s-n">{esc(t(req, "fw.send"))}</span><span class="s-s">{esc(t(req, "fw.send_sos"))}</span></button></div>
</form>"""


@route(r"/messenger/to/(?P<uid>\d+)", methods=("GET", "POST"))
def message_to(req, uid):
    u = req.user
    target = db.q1("SELECT * FROM users WHERE id=? AND is_active=1", (int(uid),))
    if not target or target["id"] == u["id"]:
        raise HTTPError(404)
    f = founder()
    to_founder = bool(f and f["id"] == target["id"])
    err = ""
    if to_founder:
        def pick(name, n, default):
            v = req.f(name) if req.method == "POST" else ""
            return int(v) if v.isdigit() and int(v) < n else default
        vals = {"body": req.f("body") if req.method == "POST" else "", "topic": pick("topic", len(FW_TOPICS), 5),
                "raised": pick("raised", len(FW_RAISED), 0),
                "sos": req.f("sos") == "1" or (req.method == "POST" and req.query.get("sos") == "1" and not req.f("topic"))
                       if req.method == "POST" else req.query.get("sos") == "1"}
        if req.method == "POST":
            day_ago = (db.local_now() - timedelta(hours=24)).strftime("%Y-%m-%d %H:%M:%S")
            sent = db.q("SELECT kind FROM feedback WHERE author_id=? AND recipient_id=? AND kind IN ('message','sos') AND created_at>=?",
                        (u["id"], target["id"], day_ago))
            if not (20 <= len(vals["body"].strip()) <= 5000):
                err = t(req, "fm.err_body")
            elif len(sent) >= 3 or (vals["sos"] and sum(1 for x in sent if x["kind"] == "sos") >= 1):
                err = t(req, "fm.limit")           # kuniga 3 ta, shoshilinchi 1 ta - keyin bo'lim rahbariga
            else:
                # Mavzu va "rahbar bilan gaplashganmi" xabar boshiga yoziladi (asoschi darhol ko'radi)
                head = (f'[{t(req, "fw.topic_l")}: {t(req, FW_TOPICS[vals["topic"]])} · '
                        f'{t(req, "fw.raised_l")}: {t(req, FW_RAISED[vals["raised"]])}]')
                _save(req, "sos" if vals["sos"] else "message", head + "\n\n" + vals["body"].strip(), None, False, recipient_id=target["id"])
                raise Redirect(link(req, "/messenger?ok=fb.sent_ok"))
        return ui.layout(req, t(req, "fw.write"), _founder_write(req, f, vals, err))
    vals = {"body": ""}
    if req.method == "POST":
        vals = {"body": req.f("body")}
        if not (5 <= len(vals["body"]) <= 5000):
            err = t(req, "fb.err_body")
        else:
            _save(req, "message", vals["body"], None, False, recipient_id=target["id"])
            raise Redirect(link(req, "/messenger?ok=fb.sent_ok&tab=officers"))
    body = f"""<form method="post" class="card form">{ui.csrf_input(req)}
{f'<div class="flash err">{esc(err)}</div>' if err else ''}
<div class="next">{esc(t(req, "fb.msg_intro", name=target["full_name"]))}</div>
{ui.field(t(req, "fb.body"), f'<textarea name="body" rows="7" required minlength="5" maxlength="5000">{esc(vals["body"])}</textarea>')}
<button class="btn">{esc(t(req, "fb.send"))}</button></form>"""
    back = f'<a class="btn ghost" href="{esc(link(req, "/messenger"))}">← {esc(t(req, "nav.messenger"))}</a>'
    return ui.layout(req, t(req, "fb.msg_title", name=target["full_name"]), body, back)


# =====================================================================
#  KELGANLAR / YUBORILGANLAR / BITTA FIKR
# =====================================================================
def _rows(req, items, show_author=True):
    u = req.user
    read = {r["feedback_id"] for r in db.q("SELECT feedback_id FROM feedback_reads WHERE user_id=?", (u["id"],))}
    out = []
    for f in items:
        if f["kind"] == "dept":
            what = (f'{_sent_badge(req, f["sentiment"]) if f["sentiment"] else ""} <b>{esc(f["about_name"] or "—")}</b> '
                    f'{ui.dept_chip({"name": f["dname"], "color": f["dcolor"]}) if f["dname"] else ""}')
        else:
            what = f'<span class="badge {"fb-negative" if f["kind"] == "sos" else ""}">{esc(_kind_label(req, f))}</span> → {esc(f["rname"] or "—")}'
        unread = show_author and f["id"] not in read and f["author_id"] != u["id"]
        prev = esc(f["body"][:90] + ("…" if len(f["body"]) > 90 else ""))
        row = [esc(f["created_at"][:16]), what,
               f'<a href="{esc(link(req, "/messenger/%d" % f["id"]))}" class="{"unr" if unread else ""}">{prev}</a>']
        if show_author:
            row.insert(2, esc(f["author_name"]) if f["author_name"] else f'<i class="muted">{esc(t(req, "fb.anonymous"))}</i>')
        row.append(_fb_menu(req, f))
        out.append(row)
    return out


def _fb_menu(req, f):
    """⋮ menyu: Ochish va O'chirish (faqat o'z ro'yxatidan - boshqalarda xabar qoladi)."""
    return (f'<details class="kmenu"><summary aria-label="{esc(t(req, "board.menu"))}">⋮</summary><div class="kmenu-pop">'
            f'<a href="{esc(link(req, "/messenger/%d" % f["id"]))}">{esc(t(req, "fb.open"))}</a>'
            f'<form method="post" action="{esc(link(req, "/messenger/%d/hide" % f["id"]))}" data-confirm="{esc(t(req, "fb.hide_confirm"))}">'
            f'{ui.csrf_input(req)}<button class="danger">🗑 {esc(t(req, "fb.hide"))}</button></form></div></details>')


def _hidden(u):
    return {r["feedback_id"] for r in db.q("SELECT feedback_id FROM feedback_hidden WHERE user_id=?", (u["id"],))}


_SELECT = """SELECT f.*, a.full_name author_name, b.full_name about_name, r.full_name rname, d.name dname, d.color dcolor
             FROM feedback f LEFT JOIN users a ON a.id=f.author_id LEFT JOIN users b ON b.id=f.about_user_id
             LEFT JOIN users r ON r.id=f.recipient_id LEFT JOIN departments d ON d.id=f.department_id"""


@route("/messenger/inbox")
def inbox(req):
    u = req.user
    require(perms.receives_feedback(u))
    hid = _hidden(u)
    rows = [f for f in db.q(_SELECT + " ORDER BY f.id DESC LIMIT 500")
            if f["id"] not in hid and perms.can_view_feedback(u, f) and f["author_id"] != u["id"]]
    tbl = ui.table([t(req, "time.date"), t(req, "fb.about"), t(req, "fb.author"), t(req, "fb.body"), ""], _rows(req, rows)) or ui.empty(req)
    return ui.layout(req, t(req, "fb.inbox"), _subnav(req, "/messenger/inbox") + ui.card(t(req, "fb.total") + f": {len(rows)}", tbl))


@route("/messenger/sent")
def sent(req):
    u = req.user
    hid = _hidden(u)
    rows = [f for f in db.q(_SELECT + " WHERE f.author_id=? ORDER BY f.id DESC LIMIT 200", (u["id"],)) if f["id"] not in hid]
    tbl = ui.table([t(req, "time.date"), t(req, "fb.about"), t(req, "fb.body"), ""], _rows(req, rows, show_author=False))
    note = f'<p class="lead">{esc(t(req, "fb.sent_note"))}</p>'
    return ui.layout(req, t(req, "fb.sent"), _subnav(req, "/messenger/sent") + note + ui.card("", tbl or ui.empty(req)))


@route(r"/messenger/(?P<fid>\d+)/hide", methods=("POST",))
def feedback_hide(req, fid):
    """Xabarni faqat o'zining Kelganlar/Yuborganlar ro'yxatidan olib tashlash. Boshqa qabul qiluvchilarda qoladi."""
    u = req.user
    f = db.q1(_SELECT + " WHERE f.id=?", (int(fid),))
    if not f:
        raise HTTPError(404)
    require(f["author_id"] == u["id"] or perms.can_view_feedback(u, f))
    db.ex("INSERT OR IGNORE INTO feedback_hidden(feedback_id, user_id, hidden_at) VALUES (?,?,?)", (f["id"], u["id"], db.now()))
    db.audit(u["id"], "Feedback", f["id"], None, {"event": "hidden_for_self"})
    back = "/messenger/sent" if f["author_id"] == u["id"] else "/messenger/inbox"
    raise Redirect(link(req, back + "?ok=fb.hidden_ok"))


@route(r"/messenger/(?P<fid>\d+)")
def feedback_detail(req, fid):
    u = req.user
    f = db.q1(_SELECT + " WHERE f.id=?", (int(fid),))
    if not f:
        raise HTTPError(404)
    require(perms.can_view_feedback(u, f))
    db.ex("INSERT OR IGNORE INTO feedback_reads(feedback_id, user_id, read_at) VALUES (?,?,?)", (f["id"], u["id"], db.now()))
    info = [[esc(t(req, "fb.kind")), esc(_kind_label(req, f))]]
    if f["kind"] == "dept":
        info += [[esc(t(req, "fb.about")), esc(f["about_name"] or "—")],
                 [esc(t(req, "common.department")), ui.dept_chip({"name": f["dname"], "color": f["dcolor"]}) if f["dname"] else "—"]]
        if f["sentiment"]:  # eski yozuvlar
            info.append([esc(t(req, "fb.sentiment")), _sent_badge(req, f["sentiment"])])
    else:
        info.append([esc(t(req, "fb.to")), esc(f["rname"] or "—")])
    info += [[esc(t(req, "fb.author")), esc(f["author_name"]) if f["author_name"] else f'<i class="muted">{esc(t(req, "fb.anonymous"))}</i>'],
             [esc(t(req, "time.date")), esc(f["created_at"][:16])]]
    body = (f'<div class="cols"><div>{ui.card(t(req, "fb.body"), "<div class=desc>" + esc(f["body"]) + "</div>")}</div>'
            f'<div>{ui.card(t(req, "req.details"), ui.table(["", ""], info, "kv"))}</div></div>')
    back_to = "/messenger/inbox" if f["author_id"] != u["id"] and perms.receives_feedback(u) else "/messenger/sent"
    back = (f'<a class="btn ghost" href="{esc(link(req, back_to))}">← {esc(t(req, "fb.inbox" if back_to.endswith("inbox") else "fb.sent"))}</a>'
            f'<form method="post" action="{esc(link(req, "/messenger/%d/hide" % f["id"]))}" data-confirm="{esc(t(req, "fb.hide_confirm"))}">'
            f'{ui.csrf_input(req)}<button class="btn ghost danger">🗑 {esc(t(req, "fb.hide"))}</button></form>')
    title = t(req, "fb.title_about", name=f["about_name"]) if f["kind"] == "dept" else _kind_label(req, f)
    return ui.layout(req, title, body, back)
