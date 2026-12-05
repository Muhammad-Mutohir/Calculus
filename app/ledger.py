"""Founder Time Ledger: asoschining haftalik soatlari strategiya bo'yicha qayerga ketdi.

Kirish FAQAT asoschining o'z akkaunti (ledger_config.founder_user_id) uchun. Rol, rank, admin, COO hech narsa bermaydi.
Bu fayldagi jadvallar (ledger_config, ledger_labels, ledger_touches) boshqa hech qayerda - qidiruv, hisobot,
eksport, ruxsatlar sahifasi, API - ishlatilmaydi.

Hisob: hafta (dushanba-yakshanba) daqiqalarga bo'linadi. Har bir daqiqa bitta toifaga tushadi:
  - ish vaqti (work_start-work_end, ish kunlari) + asoschining ish vaqtidan tashqaridagi tadbirlari = jami;
  - tadbirlar ustma-ust tushsa - daqiqa OLDIN BOSHLANGAN tadbirning toifasiga yoziladi;
  - hech narsa bo'lmagan ish daqiqasi - Unaccounted.
"""
import hashlib
import hmac
import secrets
import time
from datetime import date, datetime, timedelta

from . import config, db

BUCKETS = ("capital", "bottleneck", "relationships", "review", "delivery", "unaccounted")
PLAN = {"capital": 40, "bottleneck": 30, "relationships": 20, "review": 10, "delivery": 0}
LABELS = ("capital", "bottleneck", "relationships", "review", "delivery", "skip")   # "skip" - hisobga olinmaydi
WEEK_MIN = 7 * 24 * 60
DEFAULT_EVENT_MIN = 60          # faqat boshlanish vaqti bo'lsa - 1 soat
UNRELIABLE_PCT = 20

# Avtomatik qoidalar (yuqoridan pastga, birinchi mos kelgani yutadi). Matn: sarlavha + tur + izoh, kichik harflarda.
RULES = (
    ("capital", ("capital", "kapital", "капитал", "hire", "hiring", "ishga olish", "ishga qabul", "nomzod", "intervyu",
                 "interview", "найм", "собеседован", "maosh", "oylik maosh", "salary", "payroll", "зарплат", "seat", "o'rin",
                 "budjet", "budget", "бюджет", "venture pul", "venture money", "moliyalash", "funding")),
    ("bottleneck", ("bottleneck", "to'siq", "tor joy", "узкое место", "boshqa ishni to'xtatgan")),
    ("relationships", ("partner", "hamkor", "investor", "инвестор", "партнер", "партнёр", "vazirlik", "ministry", "министерств",
                       "institut", "tashqi uchrashuv", "external")),
    ("review", ("kengash", "council", "совет", "review", "ko'rib chiqish", "obzor", "gate", "milestone", "bosqich yakuni",
                "juma yakuni", "hafta yakuni", "friday", "пятниц", "chorak", "quarterly", "квартал", "retro")),
    ("delivery", ("mijoz", "client", "клиент", "delivery", "topshirish", "sayt tuzat", "fix", "bug", "dizayn qil")),
)


# ---------------------------------------------------------------- sozlama
def _cfg(key, default=""):
    r = db.q1("SELECT value FROM ledger_config WHERE key=?", (key,))
    return r["value"] if r else default


def _set_cfg(key, value):
    db.ex("INSERT INTO ledger_config(key, value) VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, str(value)))


def ensure():
    """Birinchi ishga tushishda: founder_user_id hali yo'q bo'lsa - founder_email egasidan BIR MARTA olinadi.
    Keyin faqat asoschining o'zi (Telegram tasdig'i bilan) yoki server (bazaga kirish) orqali o'zgaradi."""
    if db.q1("SELECT 1 FROM ledger_config WHERE key='founder_user_id'"):
        return
    email = (db.setting("founder_email", "") or "").strip().lower()
    r = db.q1("SELECT id FROM users WHERE lower(email)=? AND is_active=1", (email,)) if email else None
    _set_cfg("founder_user_id", r["id"] if r else "")


def founder_user_id():
    v = _cfg("founder_user_id", "")
    return int(v) if v.isdigit() else None


def is_founder(u):
    """Faqat user.id bo'yicha. Rol/rank/admin hisobga olinmaydi."""
    fid = founder_user_id()
    return u is not None and fid is not None and u["id"] == fid and bool(u["is_active"])


# ---------------------------------------------------------------- hafta
def monday_of(d):
    d = d if isinstance(d, date) else date.fromisoformat(d)
    return d - timedelta(days=d.weekday())


def _hm(v, default):
    try:
        h, m = (int(x) for x in (v or default).split(":"))
        return h * 60 + m
    except ValueError:
        h, m = (int(x) for x in default.split(":"))
        return h * 60 + m


def work_days():
    raw = db.setting("work_days", "1,2,3,4,5") or "1,2,3,4,5"
    days = {int(x) for x in raw.split(",") if x.strip().isdigit() and 1 <= int(x) <= 7}
    return days or {1, 2, 3, 4, 5}


def working_minutes():
    """Hafta ichidagi ish daqiqalari (dushanba 00:00 dan boshlab sanalgan)."""
    ws, we = _hm(db.setting("work_start", "09:00"), "09:00"), _hm(db.setting("work_end", "18:00"), "18:00")
    out = set()
    if we <= ws:
        return out
    for i, wd in enumerate(range(1, 8)):
        if wd in work_days():
            out.update(range(i * 1440 + ws, i * 1440 + we))
    return out


# ---------------------------------------------------------------- toifalash
def auto_bucket(text):
    s = (text or "").lower()
    for bucket, words in RULES:
        if any(w in s for w in words):
            return bucket
    return None


def _labels():
    return {r["event_id"]: r["bucket"] for r in db.q("SELECT event_id, bucket FROM ledger_labels")}


def label_of(event_id):
    r = db.q1("SELECT bucket FROM ledger_labels WHERE event_id=?", (event_id,))
    return r["bucket"] if r else ""


def set_label(event_id, bucket):
    if bucket in ("", "auto"):
        db.ex("DELETE FROM ledger_labels WHERE event_id=?", (event_id,))
    elif bucket in LABELS:
        db.ex("""INSERT INTO ledger_labels(event_id, bucket, updated_at) VALUES (?,?,?)
                 ON CONFLICT(event_id) DO UPDATE SET bucket=excluded.bucket, updated_at=excluded.updated_at""",
              (event_id, bucket, db.now()))


def _founder_events(fu, start, end):
    """Asoschining vaqtli tadbirlari: o'zi yaratgani + unga qaratilgan (kompaniya / uning bo'limi). [(sana, e)]"""
    from . import perms
    from .views_calendar import occurrences
    rows = db.q("""SELECT * FROM calendar_events WHERE start_time != '' AND event_date <= ?
                   AND (recurrence != 'none' OR event_date >= ?)""", (end, start))
    out = []
    for e in rows:
        mine = e["creator_id"] == fu["id"]
        if not mine and (e["audience"] == "private" or not perms.event_reaches(fu, e)):
            continue
        for d in occurrences(e, start, end):
            out.append((d, e))
    return out


def _touches(fu, start, end):
    """[start, end] haftasiga tegadigan touch yozuvlari (tugash vaqti haftadan keyin 1 kungacha bo'lishi mumkin)."""
    return db.q("""SELECT * FROM ledger_touches WHERE user_id=? AND substr(ended_at,1,10) BETWEEN ? AND ?
                   ORDER BY ended_at, id""", (fu["id"], start, (date.fromisoformat(end) + timedelta(days=1)).isoformat()))


def _abs_min(monday, day_iso, hhmm):
    return (date.fromisoformat(day_iso) - monday).days * 1440 + _hm(hhmm, "00:00")


def compute(fu, monday):
    """Haftalik hisob. Qaytaradi: dict(minutes, pct, pct_round, total, items, unlabeled, delivery_top)."""
    monday = monday_of(monday)
    start, end = monday.isoformat(), (monday + timedelta(days=6)).isoformat()
    labels = _labels()
    items = []
    for d, e in _founder_events(fu, start, end):
        a = _abs_min(monday, d, e["start_time"])
        b = _abs_min(monday, d, e["end_time"]) if e["end_time"] else a + DEFAULT_EVENT_MIN
        lab = labels.get(e["id"], "")
        auto = auto_bucket(" ".join((e["title"] or "", e["kind"] or "", e["description"] or "")))
        if lab == "skip":
            continue
        items.append({"type": "event", "id": e["id"], "title": e["title"], "date": d, "start": a, "end": b,
                      "time": f'{e["start_time"]}–{e["end_time"]}' if e["end_time"] else e["start_time"],
                      "bucket": lab or auto or "unaccounted", "label": lab, "auto": auto, "href": f"/calendar/{e['id']}"})
    for x in _touches(fu, start, end):
        endt = datetime.fromisoformat(x["ended_at"])
        b = (endt.date() - monday).days * 1440 + endt.hour * 60 + endt.minute
        a = b - int(x["minutes"])
        items.append({"type": "touch", "id": x["id"], "title": x["what"], "date": x["ended_at"][:10], "start": a, "end": b,
                      "time": (endt - timedelta(minutes=int(x["minutes"]))).strftime("%H:%M") + "–" + endt.strftime("%H:%M"),
                      "bucket": "delivery", "label": "delivery", "auto": "delivery", "href": ""})
    # ustma-ust: oldin boshlangani yutadi (teng bo'lsa - avval qo'shilgan tadbir, keyin touch)
    items.sort(key=lambda i: (i["start"], 0 if i["type"] == "event" else 1, i["id"]))
    # Joriy hafta: faqat hozirgacha o'tgan vaqt (kelgusi soatlar hali "hisobsiz" emas)
    now = db.local_now()
    limit = WEEK_MIN
    if monday_of(now.date()) == monday:
        limit = (now.date() - monday).days * 1440 + now.hour * 60 + now.minute
    owner = {}
    for idx, it in enumerate(items):
        got = 0
        for m in range(max(0, it["start"]), min(limit, it["end"])):
            if m not in owner:
                owner[m] = idx
                got += 1
        it["minutes"] = got
    work = working_minutes()
    mins = dict.fromkeys(BUCKETS, 0)
    for m, idx in owner.items():
        mins[items[idx]["bucket"]] += 1
    mins["unaccounted"] += sum(1 for m in work if m < limit and m not in owner)
    total = sum(mins.values())
    pct = {k: (mins[k] * 100.0 / total if total else 0.0) for k in BUCKETS}
    deliv = {}
    for it in items:
        if it["bucket"] == "delivery" and it["minutes"]:
            key = (it["type"], it["id"])
            if key not in deliv:
                deliv[key] = dict(it)
            else:
                deliv[key]["minutes"] += it["minutes"]
    return {"monday": monday, "partial": limit < WEEK_MIN, "minutes": mins, "total": total, "pct": pct, "pct_round": _round100(pct, total),
            "items": items, "unlabeled": [i for i in items if i["type"] == "event" and i["bucket"] == "unaccounted"],
            "delivery_top": sorted(deliv.values(), key=lambda i: -i["minutes"])[:5]}


def _round100(pct, total):
    """Butun foizlar, yig'indisi doim 100 (eng katta qoldiq usuli)."""
    if not total:
        return dict.fromkeys(BUCKETS, 0)
    floors = {k: int(pct[k]) for k in BUCKETS}
    left = 100 - sum(floors.values())
    for k in sorted(BUCKETS, key=lambda k: -(pct[k] - floors[k]))[:left]:
        floors[k] += 1
    return floors


def trend(fu, monday, weeks=8):
    """Oxirgi N hafta: [(dushanba, delivery %, unaccounted %)]."""
    monday = monday_of(monday)
    out = []
    for i in range(weeks - 1, -1, -1):
        w = monday - timedelta(days=7 * i)
        c = compute(fu, w)
        out.append((w, c["pct"]["delivery"], c["pct"]["unaccounted"]))
    return out


def fmt_hm(minutes):
    h, m = divmod(int(minutes), 60)
    return f"{h} soat {m} daq." if m else f"{h} soat"


# ---------------------------------------------------------------- touch log
def add_touch(user_id, minutes, what, ended_at):
    return db.ex("INSERT INTO ledger_touches(user_id, minutes, what, ended_at, created_at) VALUES (?,?,?,?,?)",
                 (user_id, int(minutes), what[:200], ended_at, db.now()))


def touch_editable(x):
    """Touch yozuvini faqat o'sha hafta ichida tahrirlash/o'chirish mumkin."""
    return monday_of(x["ended_at"][:10]) == monday_of(db.today())


def parse_touch(arg):
    """'/touch 30 iService site fix' argumenti -> (daqiqa, matn) yoki None."""
    num, _, what = (arg or "").strip().partition(" ")
    what = " ".join(what.split())
    if not num.isdigit() or not what or len(what) > 200:
        return None
    n = int(num)
    return (n, what) if 1 <= n <= 1440 else None


def handle_touch_command(user, arg, sent_unix):
    """Telegram /touch. Asoschi bo'lmasa None (bot buyruq borligini bildirmaydi)."""
    if not is_founder(user):
        return None
    p = parse_touch(arg)
    if not p:
        return "Format: /touch <daqiqa> <nima qildingiz>\nMasalan: /touch 30 iService sayt tuzatish"
    sent = datetime.fromtimestamp(int(sent_unix or time.time()), db.company_tz()).replace(tzinfo=None) \
        if sent_unix else db.local_now()
    add_touch(user["id"], p[0], p[1], sent.strftime("%Y-%m-%d %H:%M"))
    c = compute(user, sent.date())
    return f"Yozildi. Bu hafta Delivery: {fmt_hm(c['minutes']['delivery'])}."


# ---------------------------------------------------------------- asoschini almashtirish (Telegram tasdig'i bilan)
TRANSFER_TTL = 600


def _code_hash(code):
    key = config.secret_key()
    key = key if isinstance(key, bytes) else str(key).encode()
    return hmac.new(key, b"founder-transfer:" + code.encode(), hashlib.sha256).hexdigest()


def start_transfer(fu, target_id):
    from . import telegram
    code = f"{secrets.randbelow(1000000):06d}"
    target = db.q1("SELECT full_name FROM users WHERE id=? AND is_active=1", (target_id,))
    if not target or not telegram.is_linked(fu["id"]):
        return False
    ok = telegram.send_user(fu["id"], f"MOS: asoschi akkauntini \"{target['full_name']}\"ga o'tkazish kodi: {code}\n"
                                      "Kod 10 daqiqa amal qiladi. Siz so'ramagan bo'lsangiz, hech kimga bermang.", wait=True)
    if not ok:
        return False
    _set_cfg("transfer_target", target_id)
    _set_cfg("transfer_hash", _code_hash(code))
    _set_cfg("transfer_exp", int(time.time()) + TRANSFER_TTL)
    _set_cfg("transfer_tries", 0)
    return True


def pending_transfer():
    exp = _cfg("transfer_exp", "0")
    if not _cfg("transfer_hash") or not exp.isdigit() or int(exp) < time.time():
        return None
    t = _cfg("transfer_target", "")
    return int(t) if t.isdigit() else None


def cancel_transfer():
    for k in ("transfer_target", "transfer_hash", "transfer_exp", "transfer_tries"):
        db.ex("DELETE FROM ledger_config WHERE key=?", (k,))


def confirm_transfer(code):
    target = pending_transfer()
    if not target:
        return None
    tries = int(_cfg("transfer_tries", "0") or 0) + 1
    _set_cfg("transfer_tries", tries)
    if tries > 5:
        cancel_transfer()
        return None
    if not hmac.compare_digest(_cfg("transfer_hash"), _code_hash((code or "").strip())):
        return None
    _set_cfg("founder_user_id", target)
    cancel_transfer()
    return target
