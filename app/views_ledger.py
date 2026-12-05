"""Founder Time Ledger sahifasi: /calendar/ledger.

Asoschidan boshqa HAR KIM uchun (admin, COO, rahbariyat, kirmagan foydalanuvchi) bu manzil 404:
gate route darajasida tekshiriladi - usul, Origin va kirish tekshiruvidan oldin.
"""
from datetime import timedelta
from urllib.parse import urlencode

from . import db, ledger, telegram, ui
from .i18n import t
from .web import HTTPError, Redirect, esc, route, safe_int, valid_date


def _gate(req):
    return ledger.is_founder(req.user)


def _b(req, key):
    return t(req, "led.b." + key)


def _week_href(monday):
    return "/calendar?" + urlencode({"view": "ledger", "week": monday.isoformat()})


def _post_url(monday):
    return "/calendar/ledger?" + urlencode({"week": monday.isoformat()})


def hm(req, minutes):
    h, m = divmod(int(minutes), 60)
    return t(req, "led.hm", h=h, m=m) if m else t(req, "led.h", h=h)


def _bars(req, c):
    out = []
    for k in ledger.BUCKETS:
        p = c["pct"][k]
        plan = ledger.PLAN.get(k)
        lab = f'{c["pct_round"][k]}% · ' + (t(req, "led.plan", p=plan) if plan is not None else t(req, "led.no_plan"))
        marker = f'<i class="lb-plan" style="left:{plan}%" title="{esc(t(req, "led.plan", p=plan))}"></i>' if plan is not None else ""
        cls = " lb-bad" if (k == "delivery" and p > 0) or (k == "unaccounted" and p > ledger.UNRELIABLE_PCT) else ""
        out.append(f'<div class="lb{cls}"><div class="lb-top"><b>{esc(_b(req, k))}</b>'
                   f'<span>{esc(lab)} · {esc(hm(req, c["minutes"][k]))}</span></div>'
                   f'<div class="lb-bar"><span class="lb-fill" style="width:{p:.2f}%"></span>{marker}</div></div>')
    total = f'<p class="muted small">{esc(t(req, "led.total", h=hm(req, c["total"])))}' + \
        (f' · {esc(t(req, "led.partial"))}' if c["partial"] else "") + '</p>'
    return f'<div class="lbars">{"".join(out)}</div>{total}'


def _delivery_tile(req, c):
    m, p = c["minutes"]["delivery"], c["pct_round"]["delivery"]
    red = " red" if m > 0 else ""
    return (f'<div class="ltile{red}"><small>{esc(_b(req, "delivery"))}</small><b>{esc(hm(req, m))} · {p}%</b>'
            f'<span>{esc(t(req, "led.delivery_line"))}</span></div>')


def _trend(req, rows):
    w, h, pad = 560, 170, 38
    top = max([20.0] + [max(d, u) for _, d, u in rows])
    top = min(100.0, (int(top) // 10 + 1) * 10)
    n = len(rows)

    def pt(i, v):
        x = pad + (w - 2 * pad) * (i / max(1, n - 1))
        y = h - pad - (h - 2 * pad) * (v / top)
        return f"{x:.1f},{y:.1f}"
    dl = " ".join(pt(i, d) for i, (_, d, _) in enumerate(rows))
    ul = " ".join(pt(i, u) for i, (_, _, u) in enumerate(rows))
    labels = "".join(f'<text x="{pad + (w - 2 * pad) * (i / max(1, n - 1)):.1f}" y="{h - 6}" text-anchor="middle">{m.strftime("%d.%m")}</text>'
                     for i, (m, _, _) in enumerate(rows))
    grid = "".join(f'<line x1="{pad}" x2="{w - pad}" y1="{h - pad - (h - 2 * pad) * g / top:.1f}" y2="{h - pad - (h - 2 * pad) * g / top:.1f}"/>'
                   f'<text x="4" y="{h - pad - (h - 2 * pad) * g / top + 4:.1f}">{g}%</text>'
                   for g in range(0, int(top) + 1, max(10, int(top) // 4 // 10 * 10 or 10)))
    dots = "".join(f'<circle class="tr-d" cx="{pt(i, d).split(",")[0]}" cy="{pt(i, d).split(",")[1]}" r="3"><title>{d:.0f}%</title></circle>'
                   f'<circle class="tr-u" cx="{pt(i, u).split(",")[0]}" cy="{pt(i, u).split(",")[1]}" r="3"><title>{u:.0f}%</title></circle>'
                   for i, (_, d, u) in enumerate(rows))
    svg = (f'<svg class="ltrend" viewBox="0 0 {w} {h}" role="img" aria-label="{esc(t(req, "led.trend"))}">'
           f'<g class="tr-grid">{grid}</g><polyline class="tr-d" points="{dl}"/><polyline class="tr-u" points="{ul}"/>{dots}'
           f'<g class="tr-x">{labels}</g></svg>')
    legend = (f'<div class="tr-leg"><span><i class="tr-d"></i>{esc(_b(req, "delivery"))}</span>'
              f'<span><i class="tr-u"></i>{esc(_b(req, "unaccounted"))}</span></div>')
    return svg + legend


def _rule_href(req, it):
    title = t(req, "led.rule_title", what=it["title"])[:200]
    desc = t(req, "led.rule_desc", h=hm(req, it["minutes"]), date=it["date"])
    return "/tasks/new?" + urlencode({"title": title, "desc": desc})


def _top_delivery(req, c):
    rows = []
    for it in c["delivery_top"]:
        name = f'<a href="{esc(it["href"])}">{esc(it["title"])}</a>' if it["href"] else esc(it["title"])
        kind = t(req, "led.touch") if it["type"] == "touch" else t(req, "led.event")
        rows.append([name + f' <small class="muted">{esc(kind)}</small>', esc(it["date"]), esc(hm(req, it["minutes"])),
                     f'<a class="btn sm" href="{esc(_rule_href(req, it))}">{esc(t(req, "led.to_rule"))}</a>'])
    return ui.table([t(req, "led.item"), t(req, "cal.date"), t(req, "led.hours"), ""], rows) or \
        f'<p class="muted">{esc(t(req, "led.no_delivery"))}</p>'


def _label_select(req, it, post):
    opts = [("auto", t(req, "led.auto") + (f' ({_b(req, it["auto"])})' if it["auto"] else f' ({t(req, "led.unmatched")})'))]
    opts += [(k, t(req, "led.b." + k)) for k in ledger.LABELS]
    sel = ui.opt_list(opts, it["label"] or "auto")
    return (f'<form method="post" action="{esc(post)}" class="inline">{ui.csrf_input(req)}<input type="hidden" name="action" value="label">'
            f'<input type="hidden" name="event" value="{int(it["id"])}">'
            f'<select name="bucket" data-autosubmit aria-label="{esc(t(req, "led.bucket"))}">{sel}</select>'
            f'<noscript><button class="btn sm">OK</button></noscript></form>')


def _events_table(req, c, post):
    seen, rows = set(), []
    for it in sorted(c["items"], key=lambda i: (i["date"], i["start"])):
        if it["type"] != "event":
            continue
        key = (it["id"], it["date"])
        if key in seen:
            continue
        seen.add(key)
        rows.append([esc(it["date"]), esc(it["time"]), f'<a href="{esc(it["href"])}">{esc(it["title"])}</a>',
                     esc(hm(req, it["minutes"])), _label_select(req, it, post)])
    skipped = db.q("""SELECT e.id, e.title FROM ledger_labels l JOIN calendar_events e ON e.id=l.event_id
                      WHERE l.bucket='skip' ORDER BY e.title LIMIT 50""")
    sk = ""
    if skipped:
        sk = (f'<details class="lskip"><summary>{esc(t(req, "led.skipped", n=len(skipped)))}</summary><ul>' +
              "".join(f'<li><a href="/calendar/{r["id"]}">{esc(r["title"])}</a> '
                      f'<form method="post" action="{esc(post)}" class="inline">{ui.csrf_input(req)}<input type="hidden" name="action" value="label">'
                      f'<input type="hidden" name="event" value="{r["id"]}"><input type="hidden" name="bucket" value="auto">'
                      f'<button class="btn ghost sm">{esc(t(req, "led.unskip"))}</button></form></li>' for r in skipped) + "</ul></details>")
    body = ui.table([t(req, "cal.date"), t(req, "led.time"), t(req, "led.event"), t(req, "led.counted"), t(req, "led.bucket")], rows)
    return (body or f'<p class="muted">{esc(t(req, "led.no_events"))}</p>') + sk


def _touches(req, u, monday):
    start, end = monday.isoformat(), (monday + timedelta(days=6)).isoformat()
    rows = db.q("SELECT * FROM ledger_touches WHERE user_id=? AND substr(ended_at,1,10) BETWEEN ? AND ? ORDER BY ended_at DESC",
                (u["id"], start, end))
    csrf = ui.csrf_input(req)
    post = esc(_post_url(monday))
    items = []
    for x in rows:
        if ledger.touch_editable(x):
            items.append(f'<li><form method="post" action="{post}" class="ltouch">{csrf}<input type="hidden" name="touch" value="{x["id"]}">'
                         f'<span class="muted">{esc(x["ended_at"])}</span>'
                         f'<input name="minutes" type="number" min="1" max="1440" value="{int(x["minutes"])}" aria-label="{esc(t(req, "led.minutes"))}">'
                         f'<input name="what" maxlength="200" value="{esc(x["what"])}" aria-label="{esc(t(req, "led.what"))}">'
                         f'<button class="btn ghost sm" name="action" value="touch_edit">{esc(t(req, "common.save"))}</button>'
                         f'<button class="btn ghost sm danger" name="action" value="touch_delete">{esc(t(req, "common.delete"))}</button></form></li>')
        else:
            items.append(f'<li class="ltouch"><span class="muted">{esc(x["ended_at"])}</span> <b>{esc(t(req, "led.min", m=int(x["minutes"])))}</b> {esc(x["what"])}</li>')
    lst = f'<ul class="ltouches">{"".join(items)}</ul>' if items else f'<p class="muted">{esc(t(req, "led.no_touch"))}</p>'
    add = ""
    if monday == ledger.monday_of(db.today()):
        add = (f'<form method="post" action="{post}" class="ltouch ladd">{csrf}<input type="hidden" name="action" value="touch_add">'
               f'<input name="minutes" type="number" min="1" max="1440" required placeholder="30" aria-label="{esc(t(req, "led.minutes"))}">'
               f'<input name="what" maxlength="200" required placeholder="{esc(t(req, "led.what_ph"))}" aria-label="{esc(t(req, "led.what"))}">'
               f'<button class="btn sm">+ {esc(t(req, "led.add_touch"))}</button></form>')
    hint = f'<p class="hint">{esc(t(req, "led.touch_hint"))}</p>'
    return lst + add + hint


def _transfer(req, u, monday):
    csrf = ui.csrf_input(req)
    post = esc(_post_url(monday))
    target = ledger.pending_transfer()
    if target:
        name = (db.q1("SELECT full_name FROM users WHERE id=?", (target,)) or {"full_name": "?"})["full_name"]
        return (f'<p>{esc(t(req, "led.tr_pending", name=name))}</p>'
                f'<form method="post" action="{post}" class="ltouch">{csrf}<input name="code" inputmode="numeric" maxlength="6" required autocomplete="one-time-code" placeholder="000000">'
                f'<button class="btn sm" name="action" value="transfer_confirm">{esc(t(req, "led.tr_confirm"))}</button>'
                f'<button class="btn ghost sm" name="action" value="transfer_cancel" formnovalidate>{esc(t(req, "common.cancel"))}</button></form>')
    users = db.q("SELECT id, full_name FROM users WHERE is_active=1 AND id!=? ORDER BY full_name", (u["id"],))
    opts = ui.opt_list([("", "—")] + [(str(x["id"]), x["full_name"]) for x in users], "")
    return (f'<p class="muted small">{esc(t(req, "led.tr_note"))}</p>'
            f'<form method="post" action="{post}" class="ltouch" data-confirm="{esc(t(req, "led.tr_ask"))}">{csrf}<select name="target" required>{opts}</select>'
            f'<button class="btn ghost sm" name="action" value="transfer_start">{esc(t(req, "led.tr_start"))}</button></form>')


@route("/calendar/ledger", methods=("GET", "POST"), gate=_gate)
def ledger_page(req):
    u = req.user
    wk = req.query.get("week") or ""
    monday = ledger.monday_of(wk if valid_date(wk) else db.today())
    if req.method == "POST":
        _post(req, u, monday)
        raise Redirect(_week_href(monday) + "&ok=common.saved")
    raise Redirect(_week_href(monday))


def render(req, toggle):
    """/calendar?view=ledger - Hafta | Oy | Yil kabi kalendar sahifasining ichida. Faqat asoschi (chaqiruvchi tekshiradi)."""
    u = req.user
    wk = req.query.get("week") or ""
    monday = ledger.monday_of(wk if valid_date(wk) else db.today())
    db.audit(u["id"], "Founder ledger viewed", None, None, None)          # mazmunsiz
    c = ledger.compute(u, monday)
    prev_w, next_w = monday - timedelta(days=7), monday + timedelta(days=7)
    sun = monday + timedelta(days=6)
    title_rng = f"{monday.strftime('%d.%m')} – {sun.strftime('%d.%m.%Y')}"
    bar = (f'<div class="cal-bar">{toggle}<div class="cal-bar-r">'
           f'<div class="cal-nav"><a class="cal-arr" href="{esc(_week_href(prev_w))}" aria-label="{esc(t(req, "cal.prev_week"))}">‹</a>'
           f'<b>{esc(title_rng)}</b><a class="cal-arr" href="{esc(_week_href(next_w))}" aria-label="{esc(t(req, "cal.next_week"))}">›</a></div>'
           f'<a class="btn ghost sm" href="/calendar?view=ledger">{esc(t(req, "cal.today"))}</a></div></div>')
    warn = ""
    if c["pct"]["unaccounted"] > ledger.UNRELIABLE_PCT:
        warn = f'<div class="flash warn" role="status">⚠ {esc(t(req, "led.unreliable"))}</div>'
    unl = c["unlabeled"]
    unl_note = f'<p class="hint">{esc(t(req, "led.unlabeled_note", n=len({i["id"] for i in unl})))}</p>' if unl else ""
    post = _post_url(monday)
    return (f'{bar}<p class="led-lead">🔒 {esc(t(req, "led.lead"))}</p>{warn}'
            f'<div class="lgrid"><div>{ui.card(t(req, "led.plan_vs_actual"), _bars(req, c))}</div>'
            f'<div>{_delivery_tile(req, c)}{ui.card(t(req, "led.trend"), _trend(req, ledger.trend(u, monday)))}</div></div>'
            f'{ui.card(t(req, "led.top_delivery"), _top_delivery(req, c))}'
            f'{ui.card(t(req, "led.events"), unl_note + _events_table(req, c, post))}'
            f'{ui.card(t(req, "led.touch_log"), _touches(req, u, monday))}'
            f'<details class="lfounder"{" open" if ledger.pending_transfer() else ""}>'
            f'<summary>{esc(t(req, "led.founder_acc"))}</summary>{_transfer(req, u, monday)}</details>')


def _post(req, u, monday):
    back = _week_href(monday)
    action = req.f("action")
    if action == "label":
        eid = req.fi("event")
        if not eid or not db.q1("SELECT 1 FROM calendar_events WHERE id=?", (eid,)) or req.f("bucket") not in ("auto",) + ledger.LABELS:
            raise HTTPError(400)
        ledger.set_label(eid, req.f("bucket"))
    elif action == "touch_add":
        p = ledger.parse_touch(f'{req.f("minutes")} {req.f("what")}')
        if not p:
            raise Redirect(back + "&err=err.invalid")
        ledger.add_touch(u["id"], p[0], p[1], db.local_now().strftime("%Y-%m-%d %H:%M"))
    elif action in ("touch_edit", "touch_delete"):
        x = db.q1("SELECT * FROM ledger_touches WHERE id=? AND user_id=?", (req.fi("touch") or 0, u["id"]))
        if not x or not ledger.touch_editable(x):
            raise HTTPError(400)
        if action == "touch_delete":
            db.ex("DELETE FROM ledger_touches WHERE id=?", (x["id"],))
        else:
            p = ledger.parse_touch(f'{req.f("minutes")} {req.f("what")}')
            if not p:
                raise Redirect(back + "&err=err.invalid")
            db.ex("UPDATE ledger_touches SET minutes=?, what=? WHERE id=?", (p[0], p[1], x["id"]))
    elif action == "transfer_start":
        target = safe_int(req.f("target"))
        if not target or target == u["id"] or not db.q1("SELECT 1 FROM users WHERE id=? AND is_active=1", (target,)):
            raise Redirect(back + "&err=err.invalid")
        if not ledger.start_transfer(u, target):
            raise Redirect(back + "&err=led.tr_no_tg")
    elif action == "transfer_cancel":
        ledger.cancel_transfer()
    elif action == "transfer_confirm":
        new_id = ledger.confirm_transfer(req.f("code"))
        if not new_id:
            raise Redirect(back + "&err=led.tr_bad_code")
        db.audit(u["id"], "Founder changed", new_id, None, None)
        telegram.send_user(u["id"], "MOS: asoschi akkaunti o'tkazildi. Founder Time Ledger endi sizga ko'rinmaydi.")
        raise Redirect("/calendar?ok=common.saved")
    else:
        raise HTTPError(400)
