"""Pul hisob-kitoblari (v2): daromad, takrorlanuvchi ulush, bankdagi pul, runway, moliya qoidalari, P&L.

Daromad = tasdiqlangan (posted) tushumlar, grant/investitsiya/qarz/o'tkazmalarsiz: ular venture hisobiga yoziladi,
M Company daromadiga qo'shilmaydi va ish haqiga ishlatilmaydi.
"""
from datetime import date

from . import db

IN_CATS = ("project", "retainer", "academy", "falco", "other_income", "grant", "investment", "loan")
OUT_CATS = ("salary", "rent", "ads", "tools", "tax", "contractor", "commission", "venture_transfer", "other_expense")
NON_REVENUE = ("grant", "investment", "loan")
METHODS = ("bank", "card", "cash")


def setting_f(key, default):
    from .web import finite_float
    return finite_float(db.setting(key, str(default)), float(default))


def month_of(d=None):
    return (d or db.today())[:7]


def prev_month(m):
    y, mm = int(m[:4]), int(m[5:7])
    return f"{y - 1}-12" if mm == 1 else f"{y}-{mm - 1:02d}"


def revenue(month, unit_ids=None, venture_id=None):
    sql = f"""SELECT COALESCE(SUM(amount),0) s FROM transactions WHERE direction='in' AND status='posted'
              AND substr(tx_date,1,7)=? AND category NOT IN ({",".join("?" * len(NON_REVENUE))})"""
    args = [month, *NON_REVENUE]
    if unit_ids is not None:
        sql += f" AND unit_id IN ({','.join(str(int(i)) for i in unit_ids) or '0'})"
    if venture_id is not None:
        sql += " AND venture_id=?"
        args.append(venture_id)
    return db.q1(sql, args)["s"]


def recurring(month):
    return db.q1("""SELECT COALESCE(SUM(amount),0) s FROM transactions WHERE direction='in' AND status='posted'
                    AND substr(tx_date,1,7)=? AND category='retainer'""", (month,))["s"]


def spend(month, unit_ids=None, category=None, venture_id=None):
    sql = "SELECT COALESCE(SUM(amount),0) s FROM transactions WHERE direction='out' AND status='posted' AND substr(tx_date,1,7)=?"
    args = [month]
    if unit_ids is not None:
        sql += f" AND unit_id IN ({','.join(str(int(i)) for i in unit_ids) or '0'})"
    if category:
        sql += " AND category=?"
        args.append(category)
    if venture_id is not None:
        sql += " AND venture_id=?"
        args.append(venture_id)
    return db.q1(sql, args)["s"]


def balance():
    """Kompaniya hisobidagi pul (bank + karta + naqd): barcha tasdiqlangan kirim - chiqim."""
    r = db.q1("""SELECT COALESCE(SUM(CASE WHEN direction='in' THEN amount ELSE -amount END),0) s
                 FROM transactions WHERE status='posted'""")
    return r["s"]


def fixed_monthly_cost():
    """Oxirgi 3 oy o'rtacha chiqimi (venture o'tkazmalarisiz)."""
    m = month_of()
    months = [prev_month(m), prev_month(prev_month(m)), prev_month(prev_month(prev_month(m)))]
    total = sum(db.q1("""SELECT COALESCE(SUM(amount),0) s FROM transactions WHERE direction='out' AND status='posted'
                         AND substr(tx_date,1,7)=? AND category!='venture_transfer'""", (x,))["s"] for x in months)
    have = sum(1 for x in months if db.q1("SELECT 1 FROM transactions WHERE substr(tx_date,1,7)=? LIMIT 1", (x,)))
    if not have:  # tarix yo'q - shu oy chiqimi
        return spend(m)
    return total / have


def runway_months():
    fixed = fixed_monthly_cost()
    return round(balance() / fixed, 1) if fixed > 0 else None


def target_sum():
    return setting_f("revenue_target_usd", 83000) * setting_f("usd_rate", 12800)


def mrr():
    return db.q1("SELECT COALESCE(SUM(monthly_fee),0) s FROM retainers WHERE status='active'")["s"]


def churn_pct(month):
    """Oy boshida faol bo'lgan retainerlardan shu oyda to'xtaganlari ulushi."""
    start = month + "-01"
    active_start = db.q1("""SELECT COUNT(*) c FROM retainers WHERE start_date < ? AND (stop_date IS NULL OR stop_date >= ?)""",
                         (start, start))["c"]
    stopped = db.q1("SELECT COUNT(*) c FROM retainers WHERE stop_date IS NOT NULL AND substr(stop_date,1,7)=?", (month,))["c"]
    return round(stopped / active_start * 100, 1) if active_start else 0.0


def avg_margin(offer_kind):
    """Yutilgan bitimlar o'rtacha marjasi: 'retainer' yoki loyiha (qolganlari)."""
    cond = "offer='retainer'" if offer_kind == "retainer" else "offer!='retainer'"
    r = db.q1(f"SELECT AVG(margin_pct) a, COUNT(*) c FROM deals WHERE stage='won' AND {cond}")
    return (round(r["a"], 1) if r["c"] else None)


def finance_rules(month=None):
    """Moliya qoidalari: [(kalit, ok, qiymat matni, chegara matni)]. ok=None - ma'lumot yetarli emas."""
    m = month or month_of()
    rev = revenue(m)
    payroll = spend(m, category="salary")
    rules = []
    pmax = setting_f("payroll_max_pct", 50)
    share = round(payroll / rev * 100, 1) if rev else None
    rules.append(("payroll", None if share is None else share <= pmax, "—" if share is None else f"{share}%", f"≤ {pmax:g}%"))
    rm = setting_f("reserve_months", 3)
    rw = runway_months()
    rules.append(("reserve", None if rw is None else rw >= rm, "—" if rw is None else f"{rw:g}", f"≥ {rm:g}"))
    for key, kind, lim in (("margin_project", "project", setting_f("margin_min_project", 50)),
                           ("margin_retainer", "retainer", setting_f("margin_min_retainer", 60))):
        a = avg_margin(kind)
        rules.append((key, None if a is None else a >= lim, "—" if a is None else f"{a:g}%", f"≥ {lim:g}%"))
    close_day = int(setting_f("close_day", 5))
    pm = prev_month(m)
    closed = db.q1("SELECT closed_at FROM month_closes WHERE month=?", (pm,))
    today = date.fromisoformat(db.today())
    if closed:
        ok = closed["closed_at"][:10] <= f"{m}-{close_day:02d}"
    else:
        ok = None if today.day <= close_day and month_of() == m else False
    rules.append(("close", ok, pm + (" ✓" if closed else ""), f"≤ {close_day}"))
    return rules


def pnl(month):
    """Har bir birlik va venture uchun oylik P&L: [(nomi, turi, kirim, chiqim, natija)]."""
    rows = []
    for d in db.q("SELECT * FROM departments WHERE is_active=1 ORDER BY unit_type, name"):
        inc, out = revenue(month, [d["id"]]), spend(month, [d["id"]])
        if inc or out or d["pnl_kind"] == "pnl":
            rows.append((d["name"], d["unit_type"], d["pnl_kind"], inc, out, inc - out, d["color"]))
    for v in db.q("SELECT * FROM ventures ORDER BY name"):
        inc = db.q1("""SELECT COALESCE(SUM(amount),0) s FROM transactions WHERE direction='in' AND status='posted'
                       AND substr(tx_date,1,7)=? AND venture_id=?""", (month, v["id"]))["s"]
        out = spend(month, venture_id=v["id"])
        if inc or out:
            rows.append((v["name"], "venture", "pnl", inc, out, inc - out, "#86754a"))
    return rows
