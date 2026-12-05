"""Demo ma'lumotlar: barcha bo'limlar, 4 xil roldagi xodimlar, 1 loyiha (Falco), arizalar, vazifalar, soatlar."""
from datetime import timedelta

from . import db, i18n, sso
from .web import hash_password

DEMO_PASSWORD = "demo1234"

SETTINGS = [
    ("company_name", "M Company", "Kompaniya nomi (sarlavhada ko'rinadi)"),
    ("base_domain", "mcompany.uz", "Asosiy domen. Bo'limlar: <subdomen>.<base_domain>"),
    ("main_host", "os.mcompany.uz", "Umumiy (kompaniya) sahifa manzili. Bo'limlar o'z subdomenida ochiladi"),
    ("use_subdomains", "0", "1 = havolalar subdomenga olib boradi (serverda). 0 = ?d=tech ko'rinishida (lokal)"),
    ("cookie_domain", "", "Serverda: .mcompany.uz (bitta login barcha subdomenlarda ishlashi uchun)"),
    ("secure_cookies", "0", "HTTPS bo'lsa 1 qiling"),
    ("currency", "so'm", "Pul birligi"),
    ("session_hours", "12", "Kirish necha soat amal qiladi"),
    ("max_departments_per_user", "2", "Bir xodim nechta bo'limga a'zo bo'la oladi"),
    ("default_lang", "uz", "Standart til"),
    ("allow_registration", "0", "MOS 2.0 da ro'yxatdan o'tish yo'q: xodimlarni admin qo'shadi"),
    ("timezone", "Asia/Tashkent", "Kompaniya vaqt mintaqasi (davomat, sanalar). Masalan: Asia/Tashkent yoki +05:00"),
    ("reminder_time", "09:00", "Vazifa muddati eslatmasi yuboriladigan soat (karta: muddatdan N kun oldin)"),
    ("work_start", "09:00", "Ish boshlanish vaqti (davomat: shundan keyin kelsa - kechikdi)"),
    ("work_end", "18:00", "Ish tugash vaqti (davomat so'rov formasida standart)"),
    ("late_grace_min", "10", "Kechikish uchun ruxsat etilgan daqiqalar (09:10 gacha - vaqtida)"),
    ("month_hours", "176", "Bir oydagi ish soatlari. Soatlik narx = oylik maosh / shu son (xarajat hisobi uchun)"),
    ("company_about", "M Company - bu shunchaki ish joyi emas, bu tizim. Biz O'zbekistondagi bizneslar uchun avtomatlashtirish, savdo va o'sish mexanizmlarini quramiz.", "Messenger: kompaniya haqida qisqa matn"),
    ("company_channel_url", "", "Messenger: kompaniyaning yopiq kanali (https://t.me/+...) - \"Inner Circle\" tugmasi"),
    ("general_channel_url", "", "Messenger: umumiy kanal (https://t.me/...) - \"Biz haqimizda\" blokidagi \"Umumiy kanalni ochish\" tugmasi"),
    ("founder_email", "", "Asoschi (Messenger sahifasidagi SOS murojaatlar shu odamga boradi)"),
    ("work_days", "1,2,3,4,5", "Ish kunlari: 1 = dushanba ... 7 = yakshanba (Founder Time Ledger ish soatlari)"),
    # MOS 2.0: kirish va bot
    ("device_approval", "linked", "Yangi qurilmani Telegram'da tasdiqlash: off = yo'q, linked = Telegram ulanganlar uchun, required = hamma uchun (ulanmagan xodim kira olmaydi)"),
    ("help_contact", "Kirish va hisob bo'yicha: COO. Texnik muammo: Tech bo'limi.", "Botdagi /yordam javobi va kirish sahifasidagi murojaat matni"),
    ("morning_time", "08:30", "Ertalabki xabar vaqti (bot)"),
    ("morning_days", "1,2,3,4,5", "Ertalabki xabar kunlari: 1 = dushanba ... 7 = yakshanba"),
    ("friday_time", "18:00", "Juma 'Hafta yakuni' xabari vaqti (bot)"),
    ("recognition_deadline", "16:00", "Juma kuni 'Hafta ustasi' shu vaqtgacha tanlanadi"),
    ("rules_version", "2.0", "MOS qoidalari versiyasi. O'zgartirilsa, har bir xodim qoidalarni qayta qabul qiladi"),
    ("founder_bio", "M Company, Falco va boshqa loyihalar asoschisi. Maqsad: savdo, marketing va texnologiyani bitta tizimga birlashtirgan O'zbekistondagi eng kuchli kompaniyani qurish.", "Messenger sahifasidagi asoschi haqida matn"),
]

DEPARTMENTS = [
    # code, name, subdomain, color, logo, description
    ("tech", "M Tech", "tech", "#0061fe", "tech.png", "Dasturlash, saytlar, botlar va IT infratuzilma."),
    ("media", "Media", "media", "#e9c22e", "media.png", "Video, foto, montaj va kontent ishlab chiqarish."),
    ("marketing", "Marketing", "marketing", "#b2271d", "marketing.png", "Reklama, SMM, kampaniyalar va brend."),
    ("sales", "Sales", "sales", "#a6261d", "sales.png", "Sotuv, mijozlar bilan ishlash, CRM."),
    ("finance", "Finance", "finance", "#337632", "finance.png", "Buxgalteriya, to'lovlar, byudjet va hisobotlar."),
    ("operations", "Operations", "operations", "#585858", "operations.png", "Jarayonlar, ta'minot, ofis va logistika."),
    ("hr", "HR", "hr", "#3a7bff", "hr.png", "Xodimlarni yollash, o'qitish va kadrlar."),
    ("culture", "M Culture", "culture", "#0E7C7B", "m-culture.png", "Korporativ madaniyat, tadbirlar va ichki kommunikatsiya."),
    ("academy", "M Academy", "academy", "#1f4fd1", "academy.png", "Ta'lim dasturlari va kurslar."),
    ("falco", "Falco", "falco", "#86754a", "falco.png", "Falco ta'lim platformasi: falco.uz sayti, Falco OS va Telegram bot."),
]

# Bo'limlarning o'z tizimlari. Har bir bo'limda bittadan:
#  - alohida ishlayotganlari (Falco OS) - M OS dan bitta kirish (SSO) bilan ochiladi;
#  - qolganlari M OS ichida, bo'limning o'z subdomenida (status "internal").
APPS = [
    # dept, code, name, url, description, logo
    ("falco", "falco-os", "Falco OS", "https://os.falco.uz", "Falco ichki tizimi: talabalar arizalari, guruhlar, Telegram bot.", "falco-bird.png"),
]

# Xodimlar bo'limi uchun: kasbi va darajasi
PROFILES = {
    "jasur": ("Texnik direktor", "lead"), "dilnoza": ("Media rahbari", "lead"), "sardor": ("Marketing rahbari", "lead"),
    "kamola": ("Bosh buxgalter", "senior"), "sevara": ("Falco menejeri", "senior"),
    "bekzod": ("Full Stack dasturchi", "middle"), "otabek": ("Backend dasturchi", "middle"), "madina": ("Videograf", "junior"),
    "nilufar": ("SMM mutaxassisi", "junior"), "shahzod": ("Moliyachi", "junior"), "malika": ("Savdo agenti", "junior"),
    "javohir": ("Falco dasturchisi", "middle"),
}

USERS = [
    # name, email, role, hourly_cost, primary, secondary
    ("Tizim Administratori", "admin@mcompany.uz", "admin", 0, None, None),
    ("Aziz Karimov", "ceo@mcompany.uz", "executive", 250000, None, None),
    ("Jasur Tursunov", "jasur@mcompany.uz", "head", 180000, "tech", None),
    ("Dilnoza Rahimova", "dilnoza@mcompany.uz", "head", 160000, "media", None),
    ("Sardor Aliyev", "sardor@mcompany.uz", "head", 150000, "marketing", None),
    ("Kamola Usmonova", "kamola@mcompany.uz", "head", 150000, "finance", None),
    ("Bekzod Yusupov", "bekzod@mcompany.uz", "member", 90000, "tech", "media"),
    ("Otabek Ergashev", "otabek@mcompany.uz", "member", 110000, "tech", None),
    ("Madina Qodirova", "madina@mcompany.uz", "member", 80000, "media", None),
    ("Nilufar Saidova", "nilufar@mcompany.uz", "member", 75000, "marketing", "sales"),
    ("Shahzod Nazarov", "shahzod@mcompany.uz", "member", 85000, "finance", None),
    ("Malika Hasanova", "malika@mcompany.uz", "member", 70000, "sales", None),
    ("Sevara Olimova", "sevara@mcompany.uz", "head", 160000, "falco", None),
    ("Javohir Rasulov", "javohir@mcompany.uz", "member", 85000, "falco", "marketing"),
]


def reset():
    conn = db.get()
    for tbl in ("signups", "attendance_requests", "attendance", "feedback_reads", "feedback", "calendar_targets", "calendar_events", "event_kinds", "sso_used", "dept_apps", "sessions", "notifications", "request_comments", "timelogs", "tasks", "requests", "board_departments", "board_columns", "boards", "ventures", "memberships",
                "users", "departments", "audit_log", "settings", "translations"):
        conn.execute(f"DELETE FROM {tbl}")
    conn.commit()


def ensure_settings():
    from . import rituals
    db.get().executemany("INSERT OR IGNORE INTO settings(key, value, description) VALUES (?,?,?)", SETTINGS)
    # MOS 2.0: ro'yxatdan o'tish yopiq; eski bazadagi "M Company OS" nomi
    db.get().execute("UPDATE settings SET value='0' WHERE key='allow_registration'")
    db.get().commit()
    rituals.ensure_lines()


def _structure(now):
    """Kompaniya tuzilmasi (demo emas): bo'limlar va ularning tizimlari. -> {kod: id}"""
    dept = {}
    for code, name, sub, color, logo, desc in DEPARTMENTS:
        dept[code] = db.ex("INSERT INTO departments(code, name, subdomain, color, logo, description, created_at) VALUES (?,?,?,?,?,?,?)",
                           (code, name, sub, color, logo, desc, now))
    for dp, code, name, url, desc, logo in APPS:
        db.ex("""INSERT INTO dept_apps(department_id, code, name, url, sso_path, sso_enabled, sso_secret, description, logo,
                 migration_status, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
              (dept[dp], code, name, url, "/sso", 1, sso.new_secret(), desc, logo, "external", now))
    with_app = {a[0] for a in APPS}
    for code, name, sub, color, logo, desc in DEPARTMENTS:
        if code in with_app:
            continue
        db.ex("""INSERT INTO dept_apps(department_id, code, name, url, sso_path, sso_enabled, sso_secret, description, logo,
                 migration_status, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
              (dept[code], f"{code}-os", f"{name} OS", "", "/sso", 0, sso.new_secret(),
               f"{name} bo'limining ichki tizimi: vazifalar, arizalar, xodimlar va hisobotlar.", logo, "internal", now))
    return dept


def bootstrap():
    """Ishga tushirish (production): demo ma'lumotsiz toza baza - sozlamalar, tarjimalar, bo'limlar, tizimlar,
    v2 tuzilmasi (birliklar, o'rinlar, Core venturelar). Foydalanuvchilar yo'q: admin `run.py createadmin` bilan yaratiladi."""
    from . import seed_v2
    db.init()
    ensure_settings()
    i18n.sync_defaults()
    if not db.q1("SELECT id FROM departments LIMIT 1"):
        _structure(db.now())
        db.get().commit()
    seed_v2.ensure()
    if db.q1("SELECT id FROM users LIMIT 1"):
        from . import dept_cards, ledger
        ledger.ensure()
        dept_cards.ensure()
        dept_cards.ensure_channels()
        dept_cards.ensure_logos()
        dept_cards.ensure_logos_v3()
        from . import rq2
        rq2.migrate()
    return not db.q1("SELECT id FROM users LIMIT 1")


def run():
    db.init()
    ensure_settings()
    i18n.sync_defaults()
    if db.q1("SELECT id FROM users LIMIT 1"):
        from . import dept_cards, ledger, seed_v2
        seed_v2.ensure()
        ledger.ensure()
        dept_cards.ensure()
        dept_cards.ensure_channels()
        dept_cards.ensure_logos()
        dept_cards.ensure_logos_v3()
        from . import rq2
        rq2.migrate()
        return False
    now = db.now()
    # Demo: asoschi - ceo@mcompany.uz (serverda bu sozlama bo'sh, admin o'zi belgilaydi)
    db.ex("UPDATE settings SET value='ceo@mcompany.uz' WHERE key='founder_email' AND value=''")
    dept = _structure(now)
    pw = hash_password(DEMO_PASSWORD)
    user = {}
    for name, email, role, cost, prim, sec in USERS:
        first, _, last = name.partition(" ")
        prof, level = PROFILES.get(email.split("@")[0], ("", ""))
        uid = db.ex("""INSERT INTO users(full_name, email, role, hourly_cost, password_hash, phone, first_name, last_name, profession, level,
                       telegram, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (name, email, role, cost, pw, "+9989000000%02d" % (len(user) + 1), first, last, prof, level,
                     email.split("@")[0] + "_mcompany", now))
        user[email.split("@")[0]] = uid
        db.ex("UPDATE users SET monthly_salary=?, salary_start=? WHERE id=?", (round(cost * db.MONTH_HOURS_DEFAULT), db.today()[:8] + "01", uid))
        if prim:
            db.ex("INSERT INTO memberships(user_id, department_id, is_primary, is_head) VALUES (?,?,1,?)",
                  (uid, dept[prim], 1 if role == "head" else 0))
        if sec:
            db.ex("INSERT INTO memberships(user_id, department_id, is_primary, is_head) VALUES (?,?,0,0)", (uid, dept[sec]))
    cost = {u: db.q1("SELECT hourly_cost FROM users WHERE id=?", (i,))["hourly_cost"] for u, i in user.items()}

    today = db.local_now().date()
    d = lambda n: (today - timedelta(days=n)).isoformat()  # noqa: E731
    falco = db.ex("""INSERT INTO ventures(code, name, description, status, budget, start_date, end_date, lead_department_id, logo, created_at)
                     VALUES (?,?,?,?,?,?,?,?,?,?)""",
                  ("falco-miniapp", "Falco Mini App", "Falco uchun Telegram Mini App: talabalar kurslarni, jadvalni va natijalarni bot ichida ko'radi. "
                   "Falco bo'limi boshqaradi; M Tech dasturlaydi, Media va Marketing kontent va reklama qiladi.", "active", 150_000_000, d(60),
                   (today + timedelta(days=120)).isoformat(), dept["falco"], "falco.png", now))

    def task(title, dpt, assignee, status, prio="normal", due=None, est=0, req=None, creator=None):
        return db.ex("""INSERT INTO tasks(title, description, department_id, venture_id, assignee_id, creator_id, request_id, status,
                        priority, due_date, estimated_hours, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                     (title, "", dept[dpt], falco, user[assignee], user[creator or assignee], req, status, prio, due, est, now, now))

    def request(title, desc, frm, to, requester, status, assignee=None, prio="normal", due=None, days_ago=3):
        created = (today - timedelta(days=days_ago)).isoformat() + " 10:00:00"
        rid = db.ex("""INSERT INTO requests(number, title, description, from_department_id, to_department_id, requester_id, venture_id,
                       priority, due_date, status, assignee_id, created_at, updated_at, closed_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (f"tmp{title}", title, desc, dept[frm], dept[to], user[requester], falco, prio, due, status,
                     user[assignee] if assignee else None, created, created, created if status == "closed" else None))
        db.ex("UPDATE requests SET number=? WHERE id=?", (f"{to.upper()[:4]}-{rid:04d}", rid))
        if assignee:
            tid = task(f"[{to.upper()[:4]}-{rid:04d}] {title}", to, assignee,
                       {"accepted": "todo", "in_progress": "in_progress", "done": "review", "closed": "done"}[status],
                       prio, due, 4, rid, creator=None)
            db.ex("UPDATE requests SET task_id=? WHERE id=?", (tid, rid))
        db.audit(user[requester], "Request", rid, None, {"status": "new"})
        if status != "new":
            head = db.q1("SELECT user_id FROM memberships WHERE department_id=? AND is_head=1", (dept[to],))
            db.audit(head["user_id"] if head else user["admin"], "Request", rid, {"status": "new"}, {"status": status})
        return rid

    # Arizalar - har xil holatlarda (bo'limlararo)
    r1 = request("Falco uchun 30 soniyalik promo video", "Vertikal 9:16, Instagram va Telegram uchun. Logotip va ranglar brendbukdan.",
                 "tech", "media", "bekzod", "in_progress", "madina", "high", (today + timedelta(days=5)).isoformat(), 4)
    request("Falco kurs sahifasi uchun landing", "Yangi kurs uchun bitta sahifa, ro'yxatdan o'tish formasi bilan.",
            "marketing", "tech", "nilufar", "new", None, "normal", (today + timedelta(days=10)).isoformat(), 1)
    request("Oktyabr reklama byudjeti uchun hisob-faktura", "Meta va Telegram Ads to'lovlari uchun.", "marketing", "finance",
            "sardor", "done", "shahzod", "normal", None, 6)
    request("Telegram bot uchun yangi buyruqlar", "/kurslar va /jadval buyruqlari.", "media", "tech", "dilnoza", "closed",
            "otabek", "low", None, 12)
    request("Mini App uchun reklama bannerlari", "Telegram kanallar uchun 3 ta banner.", "falco", "marketing", "sevara", "new",
            None, "normal", (today + timedelta(days=8)).isoformat(), 1)
    request("Sotuv bo'limi uchun CRM eksport", "Mijozlar ro'yxatini Excel'ga chiqarish.", "sales", "tech", "malika", "accepted",
            "bekzod", "normal", (today + timedelta(days=7)).isoformat(), 2)
    db.ex("INSERT INTO request_comments(request_id, author_id, body, created_at) VALUES (?,?,?,?)",
          (r1, user["madina"], "Ssenariy tayyor, ertaga suratga olamiz. Logotipning PNG versiyasini yuboring.", now))
    db.ex("INSERT INTO request_comments(request_id, author_id, body, created_at) VALUES (?,?,?,?)",
          (r1, user["bekzod"], "Yubordim, Falco papkasida.", now))

    # Bo'lim ichki vazifalari
    task("Falco OS: rollar va ruxsatlar moduli", "tech", "otabek", "in_progress", "high", (today + timedelta(days=3)).isoformat(), 16, creator="jasur")
    task("falco.uz serverini yangilash", "tech", "jasur", "todo", "normal", None, 4)
    task("Instagram kontent rejasi (noyabr)", "media", "madina", "todo", "normal", (today + timedelta(days=2)).isoformat(), 6, creator="dilnoza")
    task("Telegram Ads kampaniyasi", "marketing", "nilufar", "review", "high", None, 8, creator="sardor")
    task("Oylik xarajatlar hisoboti", "finance", "shahzod", "todo", "normal", (today + timedelta(days=6)).isoformat(), 5, creator="kamola")
    task("Mini App uchun ekranlar ro'yxati", "falco", "javohir", "in_progress", "high", (today + timedelta(days=4)).isoformat(), 6, creator="sevara")

    # Ish vaqti
    logs = [("otabek", "tech", 0, 6, "Ruxsatlar moduli"), ("otabek", "tech", 1, 7, "Ruxsatlar moduli"),
            ("bekzod", "tech", 1, 5, "CRM eksport tahlili"), ("bekzod", "media", 2, 2, "Video uchun materiallar"),
            ("madina", "media", 0, 4, "Promo video suratga olish"), ("madina", "media", 2, 3, "Ssenariy"),
            ("jasur", "tech", 3, 3, "Server"), ("nilufar", "marketing", 1, 6, "Telegram Ads"),
            ("nilufar", "sales", 4, 2, "Sotuv skriptlari"), ("shahzod", "finance", 2, 4, "Hisob-faktura"),
            ("dilnoza", "media", 1, 2, "Kontent reja"), ("malika", "sales", 0, 5, "Mijozlar bilan qo'ng'iroqlar"),
            ("sardor", "marketing", 3, 3, "Kampaniya rejasi"), ("otabek", "tech", 35, 6, "Bot buyruqlari"),
            ("sevara", "falco", 1, 4, "Mini App rejasi"), ("javohir", "falco", 0, 5, "Ekranlar ro'yxati")]
    for who, dp, ago, h, note in logs:
        db.ex("""INSERT INTO timelogs(user_id, department_id, venture_id, work_date, hours, note, cost, created_at)
                 VALUES (?,?,?,?,?,?,?,?)""", (user[who], dept[dp], falco, d(ago), h, note, h * cost[who], now))

    # Vazifalar doskasi: Falco loyihasining vazifalari ustunlarga joylanadi
    from .views_boards import create_board
    falco_tasks = db.q("SELECT * FROM tasks WHERE venture_id=? ORDER BY id", (falco,))
    bid = create_board("Falco Tasks", "Falco Mini App loyihasining barcha vazifalari.", (today + timedelta(days=120)).isoformat(),
                       "#86754a", user["sevara"], {x["department_id"] for x in falco_tasks})
    col = {c["type"]: c["id"] for c in db.q("SELECT * FROM board_columns WHERE board_id=?", (bid,))}
    by_status = {"todo": "assigned", "in_progress": "in_progress", "review": "in_review", "done": "approved"}
    for i, x in enumerate(falco_tasks):
        db.ex("UPDATE tasks SET board_id=?, column_id=?, position=? WHERE id=?", (bid, col[by_status[x["status"]]], i, x["id"]))

    # Kalendar: muhim kunlar
    events = [("Kompaniya umumiy yig'ilishi", "Barcha bo'limlar boshliqlari oylik natijalarni taqdim etadi. Joy: katta zal, 10:00.", 5, "meeting", None, "ceo"),
              ("Korporativ dam olish kuni", "Ofis yopiq. Navbatchi xodimlar ro'yxati bo'lim boshliqlarida.", 12, "holiday", None, "admin"),
              ("Falco OS: rollar moduli topshirish muddati", "Rollar va ruxsatlar moduli test serverga qo'yilgan bo'lishi kerak.", 3, "task", "tech", "jasur"),
              ("Instagram kontent reja tasdig'i", "Dekabr oyi uchun kontent rejasini tayyorlab, menga yuboring.", 2, "important", "media", "dilnoza")]
    for title, desc, ahead, kind, dp, who in events:
        eid = db.ex("""INSERT INTO calendar_events(title, description, event_date, kind, department_id, creator_id, audience,
                       created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?)""",
                    (title, desc, (today + timedelta(days=ahead)).isoformat(), kind, dept[dp] if dp else None, user[who],
                     "chosen" if dp else "company", now, now))
        if dp:
            db.ex("INSERT INTO calendar_targets(event_id, department_id) VALUES (?,?)", (eid, dept[dp]))
    # Har yili takrorlanadigan bayram va startap uchun belgi
    db.ex("""INSERT INTO calendar_events(title, description, event_date, kind, creator_id, audience, recurrence, created_at, updated_at)
             VALUES (?,?,?,?,?,?,?,?,?)""", ("Navro'z bayrami", "Dam olish kuni.", f"{today.year}-03-21", "holiday",
                                             user["admin"], "company", "yearly", now, now))
    eid = db.ex("""INSERT INTO calendar_events(title, description, event_date, kind, creator_id, audience, recurrence, link,
                   created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)""",
                ("Falco: oylik demo", "Startap jamoasi oy natijalarini ko'rsatadi.", today.replace(day=min(today.day, 28)).isoformat(),
                 "meeting", user["ceo"], "chosen", "monthly", "https://falco.uz", now, now))
    db.ex("INSERT INTO calendar_targets(event_id, venture_id) VALUES (?,?)", (eid, falco))

    # Messenger: xodimlar haqida fikrlar
    fbs = [("madina", "tech", "otabek", "positive", "Otabek bizga sayt uchun bannerlarni tez va sifatli ulab berdi. Rahmat!", 0),
           ("nilufar", "media", "madina", "negative", "Video uchun materiallar kelishilgan muddatdan 3 kun kech topshirildi.", 1)]
    for author, dp, about, s_, body, anon in fbs:
        db.ex("""INSERT INTO feedback(kind, author_id, department_id, about_user_id, sentiment, body, is_anonymous, created_at)
                 VALUES ('dept',?,?,?,?,?,?,?)""", (None if anon else user[author], dept[dp], user[about], s_, body, anon, now))

    # Davomat: oxirgi 3 hafta (ish kunlari)
    pattern = ["present", "present", "late", "present", "wfh", "present", "absent", "present", "present", "leave",
               "present", "late", "present", "present", "wfh"]
    times_ = {"present": ("08:55", "18:05", 9.2), "late": ("09:35", "18:10", 8.6), "wfh": ("09:00", "18:00", 9.0),
              "absent": (None, None, 0), "leave": (None, None, 0)}
    for k, who in enumerate(["bekzod", "otabek", "madina", "nilufar", "shahzod", "malika", "javohir"]):
        n = 0
        for ago in range(21, 0, -1):
            dd = today - timedelta(days=ago)
            if dd.weekday() >= 5:
                continue
            st = pattern[(n + k * 3) % len(pattern)]
            n += 1
            c, l_, h = times_[st]
            db.ex("""INSERT INTO attendance(user_id, work_date, status, come_time, leave_time, hours, comment, updated_by, created_at, updated_at)
                     VALUES (?,?,?,?,?,?,?,?,?,?)""", (user[who], dd.isoformat(), st, c, l_, h, "", user[who], now, now))
    prev = today - timedelta(days=1 if today.weekday() != 0 else 3)
    db.ex("""INSERT INTO attendance_requests(user_id, work_date, type, come_time, leave_time, comment, status, created_at)
             VALUES (?,?,?,?,?,?,'pending',?)""", (user["bekzod"], prev.isoformat(), "correction", "09:00", "18:00",
                                                  "Keldim tugmasini bosishni unutibman, 9:00 da ofisda edim.", now))

    db.notify(user["jasur"], "Yangi ariza: Marketing → M Tech (Falco landing)", "/requests")
    db.audit(user["admin"], "Seed", None, None, {"departments": len(dept), "users": len(user), "ventures": 1})
    from . import seed_v2
    seed_v2.ensure()
    _demo_v2(user, dept)
    # Demo xodimlar onboarding'dan o'tgan deb belgilanadi (haqiqiy serverda har bir xodim birinchi kirishda o'tadi)
    db.ex("UPDATE users SET onboarding_done_at=?, rules_accepted_at=?, rules_version=?, tg_password_confirmed_at=?",
          (now, now, db.setting("rules_version", "2.0") or "2.0", now))
    from . import dept_cards, ledger
    ledger.ensure()
    dept_cards.ensure()
    dept_cards.ensure_channels()
    dept_cards.ensure_logos()
    dept_cards.ensure_logos_v3()
    from . import rq2
    rq2.migrate()
    return True


def _demo_v2(user, dept):
    """v2 demo: mijozlar, paketlar, lid va bitimlar, retainerlar, tushum va to'lovlar."""
    from datetime import date, timedelta
    now, today = db.now(), date.fromisoformat(db.today())
    d = lambda ago: (today - timedelta(days=ago)).isoformat()  # noqa: E731
    seller = user.get("malika") or user["bekzod"]
    pk = {}
    for name, offer, price in (("Veb-sayt (Start)", "website", 12000000), ("CRM joriy etish", "crm", 25000000),
                               ("Marketing retainer", "retainer", 9000000)):
        pk[offer] = db.ex("INSERT INTO packages(name, offer, price, created_at) VALUES (?,?,?,?)", (name, offer, price, now))
    cl = {}
    for name, contacts in (("Oila Market", "+998901112233, Telegram @oilamarket"), ("Navo Klinika", "+998935556677"),
                           ("Shahar Avto", "info@shaharavto.uz")):
        cl[name] = db.ex("INSERT INTO clients(name, contacts, owner_id, created_at) VALUES (?,?,?,?)", (name, contacts, seller, now))
    db.ex("""INSERT INTO deals(title, client_id, offer, package_id, value, margin_pct, stage, close_date, owner_id, unit_id, created_at, updated_at)
             VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""", ("Oila Market: marketing retainer", cl["Oila Market"], "retainer", pk["retainer"], 9000000, 62,
                                                  "won", d(40), seller, dept["sales"], now, now))
    db.ex("""INSERT INTO deals(title, client_id, offer, package_id, value, margin_pct, stage, close_date, owner_id, unit_id, created_at, updated_at)
             VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""", ("Navo Klinika: sayt", cl["Navo Klinika"], "website", pk["website"], 12000000, 55,
                                                  "proposal", (today + timedelta(days=10)).isoformat(), seller, dept["sales"], now, now))
    db.ex("""INSERT INTO deals(title, client_id, offer, package_id, value, margin_pct, stage, close_date, owner_id, unit_id, created_at, updated_at)
             VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""", ("Shahar Avto: CRM", cl["Shahar Avto"], "crm", pk["crm"], 25000000, 58,
                                                  "negotiation", (today + timedelta(days=20)).isoformat(), seller, dept["sales"], now, now))
    for src, contact, need, value in (("instagram", "@kafe_lola", "Sayt va menyu", 8000000), ("telegram", "+998977001122", "Reklama", 6000000),
                                      ("site", "Jamshid, 90 123 45 67", "CRM", 20000000)):
        db.ex("""INSERT INTO leads(source, contact, need, owner_id, stage, value, unit_id, created_by, created_at)
                 VALUES (?,?,?,?,?,?,?,?,?)""", (src, contact, need, seller, "new", value, dept["sales"], seller, now))
    rid = db.ex("""INSERT INTO retainers(client_id, monthly_fee, start_date, status, profit_share_pct, owner_id, created_at)
                   VALUES (?,?,?,?,?,?,?)""", (cl["Oila Market"], 9000000, d(40), "active", 5, seller, now))
    for direction, amount, cat, method, ago, unit, note in (
            ("in", 9000000, "retainer", "bank", 35, "sales", "Oila Market: oylik retainer"),
            ("in", 12000000, "project", "bank", 20, "sales", "Bir martalik loyiha to'lovi"),
            ("in", 3500000, "academy", "card", 12, "academy", "M Academy: kurs to'lovlari"),
            ("out", 4200000, "salary", "bank", 15, "tech", "Ish haqi avansi"),
            ("out", 1800000, "rent", "bank", 10, "operations", "Ofis ijarasi"),
            ("out", 900000, "ads", "card", 6, "marketing", "Instagram reklama")):
        db.ex("""INSERT INTO transactions(direction, amount, unit_id, category, method, tx_date, note, status, retainer_id, created_by, created_at)
                 VALUES (?,?,?,?,?,?,?,?,?,?,?)""", (direction, amount, dept.get(unit), cat, method, d(ago), note, "posted",
                                                    rid if cat == "retainer" else None, user["ceo"], now))
