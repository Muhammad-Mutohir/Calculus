"""v2 boshlang'ich ma'lumotlari va migratsiya. Har ishga tushishda chaqiriladi, takror yozmaydi (idempotent).

- eski rollarni rankga ko'chirish (asoschi I, rahbariyat/boshliq II, xodim IV; admin - texnik rol);
- birlik turlari (Ofis, Engine, Foundation, Venture, Zaxira) va yangi birliklar (Asoschi ofisi, X Department);
- 15 ta o'rin (seat) hujjatdagi jadvaldan;
- v2 sozlamalari (tasdiq chegarasi, moliya qoidalari, daromad maqsadi);
- Core venturelar va kalendardagi avtomatik belgilar.
"""
from . import db

SETTINGS_V2 = [
    ("approval_threshold", "5000000", "Tasdiq chegarasi (so'm): pastda - COO, teng/yuqori - Asoschi. Har chorakda yangilanadi (oxirgi 3 oy o'rtacha oylik daromadining ~2%)"),
    ("discount_limit_pct", "10", "Chegirma limiti (%): bundan katta chegirmali bitim avtomatik Asoschi tasdig'iga ketadi"),
    ("margin_min_project", "50", "Loyiha marjasi kamida (%) - pastroq bitim tasdiqqa ketadi"),
    ("margin_min_retainer", "60", "Retainer marjasi kamida (%)"),
    ("payroll_max_pct", "50", "Ish haqi daromadning ko'pi bilan necha foizi bo'lishi mumkin"),
    ("reserve_months", "3", "Zaxira kamida necha oylik doimiy xarajatga teng bo'lishi kerak"),
    ("close_day", "5", "Oylik yopilish har oyning shu sanasigacha"),
    ("revenue_target_usd", "83000", "Oylik daromad maqsadi ($): yiliga 1 mln $"),
    ("usd_rate", "12800", "1 $ necha so'm (daromad maqsadini so'mda ko'rsatish uchun)"),
    ("recurring_target_pct", "40", "Takrorlanuvchi daromad ulushi maqsadi (%)"),
    ("churn_target_pct", "3", "Retainerlar oylik churn maqsadi (% dan past)"),
    ("kpi_floor_pct", "70", "KPI shu foizdan past bo'lsa bonus yo'q"),
    ("kpi_cap_pct", "120", "Savdo bo'lmagan o'rinlar uchun KPI bonusi chegarasi (%)"),
    ("telegram_bot_token", "", "Telegram bot tokeni (@BotFather). Bot: xodim profilida ulanadi; bildirishnomalar, parolni tiklash va 2 bosqichli kirish kodlari. Bo'sh - o'chiq"),
]

# code -> (birlik turi, yuridik shaxs, P&L yoki xarajat markazi)
UNIT_TYPES = {
    "sales": ("engine", "M Company MChJ", "pnl"),
    "academy": ("engine", "M Company MChJ", "pnl"),
    "marketing": ("foundation", "M Company MChJ", "cost"),
    "media": ("foundation", "M Company MChJ", "cost"),
    "tech": ("foundation", "M Company MChJ", "cost"),
    "finance": ("foundation", "M Company MChJ", "cost"),
    "hr": ("foundation", "M Company MChJ", "cost"),
    "culture": ("foundation", "M Company MChJ", "cost"),
    "operations": ("foundation", "M Company MChJ", "cost"),
    "falco": ("venture", "MC-SYSTEMS MChJ", "pnl"),
}

NEW_UNITS = [
    # code, name, subdomain, color, type, legal, pnl, hidden, description
    ("office", "Asoschi ofisi", "office", "#111827", "office", "M Company MChJ", "cost", 0,
     "Asoschi ofisi: Chief of Staff, Kapital va venturelar."),
    ("xdept", "X Department", "xdept", "#6b7280", "reserve", "M Company MChJ", "cost", 1, "Zaxira birlik (yashirin)."),
]

# code, name, rank, unit code, reports_to code, north-star, status, is_sales, owner (dept code of head | 'founder' | None)
SEATS = [
    ("ceo", "Founder & CEO", 1, "office", None, "Oylik daromad, takrorlanuvchi ulush, sof foyda", "working", 0, "founder"),
    ("chief_of_staff", "Chief of Staff", 3, "office", "ceo", "Qarorlar o'z vaqtida bajarilishi, %", "covered", 0, None),
    ("capital", "Kapital va venturelar", 3, "office", "ceo", "Chorakda jalb qilingan kapital", "covered", 0, None),
    ("coo", "COO", 2, "operations", "ceo", "Operatsion foyda / reja", "working", 0, None),
    ("head_sales", "Head of M Sales", 2, "sales", "coo", "Oylik daromad; yangi retainerlar", "working", 1, "sales"),
    ("head_academy", "Head of M Academy", 2, "academy", "coo", "Oylik pullik o'quvchilar", "vacant", 1, "academy"),
    ("head_brand", "Head of Brand & Growth", 2, "marketing", "coo", "Oylik sifatli lidlar, lid narxi", "partial", 0, "marketing"),
    ("head_tech", "Head of M Tech & Product", 2, "tech", "coo", "O'z vaqtida topshirish %", "working", 0, "tech"),
    ("product_lead", "Product Lead", 3, "tech", "head_tech", "Paket sifatida sotilgan bitimlar ulushi", "vacant", 0, None),
    ("head_finance", "Head of Finance", 2, "finance", "coo", "Runway (oy), ish haqi / daromad ulushi", "working", 0, "finance"),
    ("head_people", "Head of People & Culture", 2, "culture", "coo", "Yollash muddati, 90 kunlik saqlanish", "covered", 0, "culture"),
    ("head_ops", "Head of Operations & PMO", 3, "operations", "coo", "SOP qamrovi, vazifalar o'z vaqtida %", "covered", 0, None),
    ("head_falco", "Head of Falco", 2, "falco", "ceo", "Faol a'zolar, M ga o'tganlar, byudjet", "working", 0, "falco"),
    ("xdept", "X Department", None, "xdept", "ceo", "", "reserve", 0, None),
]

CORE_VENTURES = [("fpv", "FPV Center"), ("multitalk", "Multitalk"), ("chronoshift", "ChronoShift")]


def _done(flag):
    return bool(db.q1("SELECT 1 FROM settings WHERE key=? AND value='1'", (flag,)))


def _mark(flag):
    db.ex("INSERT OR REPLACE INTO settings(key, value, description) VALUES (?, '1', 'v2 migratsiya belgisi')", (flag,))


def ensure():
    conn = db.get()
    conn.executemany("INSERT OR IGNORE INTO settings(key, value, description) VALUES (?,?,?)", SETTINGS_V2)
    conn.commit()
    has_users = bool(db.q1("SELECT 1 FROM users LIMIT 1"))
    now = db.now()
    founder_email = (db.setting("founder_email", "") or "").lower()
    # 1) Rollar -> ranklar (faqat rank berilmaganlar)
    for u in db.q("SELECT id, email, role FROM users WHERE rank IS NULL AND role!='admin'"):
        r = 1 if u["email"].lower() == founder_email else {"executive": 2, "head": 2}.get(u["role"], 4)
        db.ex("UPDATE users SET rank=? WHERE id=?", (r, u["id"]))
    # 2) Birlik turlari va yangi birliklar
    if not _done("v2_units"):
        for code, (typ, legal, pnl) in UNIT_TYPES.items():
            db.ex("UPDATE departments SET unit_type=?, legal_entity=?, pnl_kind=? WHERE code=?", (typ, legal, pnl, code))
        for code, name, sub, color, typ, legal, pnl, hidden, desc in NEW_UNITS:
            if not db.q1("SELECT 1 FROM departments WHERE code=? OR subdomain=?", (code, sub)):
                db.ex("""INSERT INTO departments(code, name, subdomain, color, description, unit_type, legal_entity, pnl_kind, is_hidden,
                         created_at) VALUES (?,?,?,?,?,?,?,?,?,?)""", (code, name, sub, color, desc, typ, legal, pnl, hidden, now))
        _mark("v2_units")
    # 3) O'rinlar
    if not db.q1("SELECT 1 FROM seats LIMIT 1"):
        units = {r["code"]: r["id"] for r in db.q("SELECT id, code FROM departments")}
        founder = db.q1("SELECT id FROM users WHERE lower(email)=?", (founder_email,))
        ids = {}
        for pos, (code, name, rank, unit, parent, ns, status, sales, owner) in enumerate(SEATS):
            owner_id = None
            if owner == "founder" and founder:
                owner_id = founder["id"]
            elif owner and owner in units:
                h = db.q1("""SELECT m.user_id FROM memberships m JOIN users x ON x.id=m.user_id
                             WHERE m.department_id=? AND m.is_head=1 AND x.is_active=1 LIMIT 1""", (units[owner],))
                owner_id = h["user_id"] if h else None
            ids[code] = db.ex("""INSERT INTO seats(code, name, rank, unit_id, north_star, status, is_sales, owner_id, reports_to_id,
                                 position, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                              (code, name, rank, units.get(unit), ns, status if owner_id or status in ("covered", "reserve", "vacant") else "vacant",
                               sales, owner_id, ids.get(parent), pos, now))
        for code, sid in ids.items():
            u = db.q1("SELECT id FROM departments WHERE code=?", ({"ceo": "office", "head_sales": "sales", "head_academy": "academy",
                                                                    "head_brand": "marketing", "head_tech": "tech", "head_finance": "finance",
                                                                    "head_people": "culture", "head_ops": "operations", "head_falco": "falco",
                                                                    "xdept": "xdept"}.get(code, ""),))
            if u:
                db.ex("UPDATE departments SET head_seat_id=? WHERE id=? AND head_seat_id IS NULL", (sid, u["id"]))
    # 4) Core venturelar
    if not _done("v2_ventures"):
        for code, name in CORE_VENTURES:
            if not db.q1("SELECT 1 FROM ventures WHERE code=?", (code,)):
                db.ex("""INSERT INTO ventures(code, name, description, status, venture_class, created_at)
                         VALUES (?,?,?,?,?,?)""", (code, name, "Core venture (Asoschi portfeli).", "active", "core", now))
            else:
                db.ex("UPDATE ventures SET venture_class='core' WHERE code=?", (code,))
        _mark("v2_ventures")
    # 5) Kalendar: avtomatik belgilar
    if has_users and not _done("v2_calendar"):
        creator = db.q1("SELECT id FROM users WHERE lower(email)=?", (founder_email,)) or db.q1("SELECT id FROM users ORDER BY id LIMIT 1")
        from datetime import date, timedelta
        today = date.fromisoformat(db.today())
        monday = today + timedelta(days=(7 - today.weekday()) % 7)
        qm = ((today.month - 1) // 3 + 1) * 3 + 1
        quarter = date(today.year + 1, qm - 12, 1) if qm > 12 else date(today.year, qm, 1)
        events = [
            ("Kengash yig'ilishi", "Haftalik Kengash: daromad, voronka, tasdiqlar, xavflar.", monday.isoformat(), "meeting", "weekly"),
            ("Oylik yopilish (5-sanagacha)", "Oyni yopish: barcha tushum va to'lovlar kiritilgan, P&L tayyor.",
             today.replace(day=5).isoformat(), "important", "monthly"),
            ("Choraklik o'rin va venture ko'rigi", "Har bir o'rin north-star natijasi va venture portfeli ko'rigi.",
             quarter.isoformat(), "important", "quarterly"),
            ("Milestone B ko'rigi", "Milestone B natijalari ko'rigi.", "2026-12-20", "important", "none"),
        ]
        for title, desc, d, kind, rec in events:
            db.ex("""INSERT INTO calendar_events(title, description, event_date, kind, creator_id, audience, recurrence, created_at, updated_at)
                     VALUES (?,?,?,?,?,'company',?,?,?)""", (title, desc, d, kind, creator["id"], rec, now, now))
        _mark("v2_calendar")
    conn.commit()
