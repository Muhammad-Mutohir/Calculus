"""Har bir ish maqsadga bog'lanadi (Tasks 2.18): O'rin north-star'i, Bottleneck, Mijoz yoki Venture.

Formada bitta tanlov: qiymat "seat:5" / "bn:2" / "client:3" / "venture:4". Bazada alohida ustunlar:
seat_id, bottleneck_id, client_id, venture_id (bittasi to'ldiriladi; venture qo'shimcha ravishda kirish huquqi uchun ham).
"""
from . import db, perms
from .i18n import t
from .web import esc

KINDS = (("seat", "seat_id"), ("bn", "bottleneck_id"), ("client", "client_id"), ("venture", "venture_id"))


def _rows(u):
    # O'chirilgan/yashirin bo'lim o'rinlari (seat) chiqmasin: faqat tuzilmaviy o'rinlar yoki mavjud ko'rinadigan bo'limники
    seats = db.q("""SELECT s.id, s.name, s.north_star FROM seats s LEFT JOIN departments d ON d.id=s.unit_id
                    WHERE s.status!='reserve'
                      AND (s.code IN ('ceo','coo','chief_of_staff','capital')
                           OR (s.unit_id IS NOT NULL AND COALESCE(d.is_hidden,0)=0 AND COALESCE(d.is_active,1)=1))
                    ORDER BY s.position, s.name""")
    bns = db.q("SELECT id, title FROM bottlenecks WHERE status='open' ORDER BY started_at DESC")
    clients = db.q("SELECT id, name FROM clients WHERE status!='lost' ORDER BY name") if _has("clients") else []
    vents = [v for v in db.q("SELECT * FROM ventures WHERE status!='archived' ORDER BY name") if perms.can_view_venture(u, v)]
    return seats, bns, clients, vents


def _has(table):
    return bool(db.q1("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)))


def value_of(row):
    """Qatordan (vazifa/doska) formadagi qiymat. Ustuvorlik: bottleneck, o'rin, mijoz, venture."""
    if not row:
        return ""
    keys = row.keys() if hasattr(row, "keys") else row
    for kind, col in (("bn", "bottleneck_id"), ("seat", "seat_id"), ("client", "client_id"), ("venture", "venture_id")):
        if col in keys and row[col]:
            return f"{kind}:{row[col]}"
    return ""


def select(req, u, current, required=True, name="goal"):
    seats, bns, clients, vents = _rows(u)

    def opt(v, label):
        return f'<option value="{esc(v)}"{" selected" if v == current else ""}>{esc(label)}</option>'
    groups = []
    if bns:
        groups.append(f'<optgroup label="{esc(t(req, "goal.g.bn"))}">' + "".join(opt(f"bn:{b['id']}", "⚑ " + b["title"]) for b in bns) + "</optgroup>")
    if seats:
        groups.append(f'<optgroup label="{esc(t(req, "goal.g.seat"))}">' + "".join(
            opt(f"seat:{s['id']}", s["name"] + (f" — {s['north_star']}" if s["north_star"] else "")) for s in seats) + "</optgroup>")
    if clients:
        groups.append(f'<optgroup label="{esc(t(req, "goal.g.client"))}">' + "".join(opt(f"client:{c['id']}", c["name"]) for c in clients) + "</optgroup>")
    if vents:
        groups.append(f'<optgroup label="{esc(t(req, "goal.g.venture"))}">' + "".join(opt(f"venture:{v['id']}", v["name"]) for v in vents) + "</optgroup>")
    req_attr = " required" if required else ""
    return f'<select name="{name}"{req_attr}><option value="">—</option>{"".join(groups)}</select>'


def parse(u, raw):
    """'bn:2' -> {'seat_id': None, 'bottleneck_id': 2, 'client_id': None, 'venture_id': None}; noto'g'ri - None."""
    out = {col: None for _, col in KINDS}
    if not raw:
        return out, False
    kind, _, sid = (raw or "").partition(":")
    if not sid.isdigit():
        return None, False
    i = int(sid)
    table = {"seat": "seats", "bn": "bottlenecks", "client": "clients", "venture": "ventures"}.get(kind)
    if not table or not db.q1(f"SELECT 1 FROM {table} WHERE id=?", (i,)):
        return None, False
    if kind == "venture":
        v = db.q1("SELECT * FROM ventures WHERE id=?", (i,))
        if not perms.can_view_venture(u, v):
            return None, False
    out[dict(KINDS)[kind]] = i
    return out, True


def label(req, row):
    """Vazifa/doska maqsadi: (turi, nomi, havola) yoki None."""
    v = value_of(row)
    if not v:
        return None
    kind, _, i = v.partition(":")
    i = int(i)
    if kind == "bn":
        r = db.q1("SELECT title FROM bottlenecks WHERE id=?", (i,))
        return (t(req, "goal.k.bn"), r["title"] if r else "—", f"/bottlenecks#bn{i}")
    if kind == "seat":
        r = db.q1("SELECT name, north_star FROM seats WHERE id=?", (i,))
        return (t(req, "goal.k.seat"), (r["name"] + (f" — {r['north_star']}" if r["north_star"] else "")) if r else "—", f"/org/seats/{i}")
    if kind == "client":
        r = db.q1("SELECT name FROM clients WHERE id=?", (i,))
        return (t(req, "goal.k.client"), r["name"] if r else "—", "")
    r = db.q1("SELECT name FROM ventures WHERE id=?", (i,))
    return (t(req, "goal.k.venture"), r["name"] if r else "—", f"/ventures/{i}")


def html(req, row):
    lb = label(req, row)
    if not lb:
        return f'<span class="muted">{esc(t(req, "goal.none"))}</span>'
    name = f'<a href="{esc(lb[2])}">{esc(lb[1])}</a>' if lb[2] else esc(lb[1])
    return f'<span class="goal-k">{esc(lb[0])}</span> {name}'
