"""MOS 2.0: kun va hafta ritmi - Forobiy kutubxonasi, ertalabki xabar (ish kunlari 08:30), juma "Hafta yakuni" (18:00),
"Hafta ustasi" tanlovi va /bugun.

Qoidalar (brief):
  - Qatorlar faqat tasdiqlangan kutubxonadan, tartib bilan (tasodifiy yoki AI matn emas).
  - 1-qator - to'g'ridan-to'g'ri iqtibos; qolganlari o'z so'zimiz bilan qayta hikoya: botda
    "Forobiy g'oyasi asosida, N-bet" deb belgilanadi, aniq iqtibos sifatida emas.
  - Ruscha va inglizcha matnlar TRANSLATIONS da; tarjimon tekshirib, kerak bo'lsa almashtiradi.
  - "Hafta ustasi" tanlanmagan bo'lsa, bu blok tushirib qoldiriladi; avtomatik tanlanmaydi.
"""
from datetime import timedelta

from . import db, telegram

BOOK = "Abu Nasr Forobiy, «Fozil odamlar shahri»"

# position, matn, sahifa, iqtibosmi, ertalabki, dushanba, juma
LINES = [
    (1, "Haqiqiy baxtga erishish maqsadida o'zaro yordam qiluvchi kishilarni birlashtirgan shahar — fazilatli shahardir.", "187", 1, 0, 0, 0),
    (2, "Inson yashash va kamolotga yolg'iz erisha olmaydi; bunga o'zaro yordam beradigan jamoa orqali erishadi.", "186", 0, 1, 1, 0),
    (3, "Avval maqsadni, keyin unga olib boradigan ishni bilish, so'ng o'sha ishni bajarish kerak.", "189", 0, 1, 0, 0),
    (4, "Maqsadni bilib turib, kuchni boshqa narsalarga sarflash — to'g'ri yo'l emas.", "188", 0, 1, 0, 0),
    (5, "Mahorat tug'ma emas: u mashq va tajriba bilan odatga aylanadi.", "184", 0, 1, 0, 0),
    (6, "Ta'lim so'z bilan o'rgatadi, tarbiya esa amaliy ish va tajriba bilan.", "184", 0, 0, 0, 0),
    (7, "Ko'nikma ikki yo'l bilan shakllanadi: ilhomlantiruvchi so'z bilan va qat'iy talab bilan.", "185", 0, 0, 0, 0),
    (8, "Aqlli odam o'tkir zehnini yaxshi ishga qaratadi; zehnini yomon ishga ishlatgan kishi aqlli emas, ayyordir.", "182", 0, 1, 0, 0),
    (9, "Boshqalarni kerakli ishga ruhlantira olmagan odam rahbar bo'la olmaydi.", "189", 0, 0, 0, 0),
    (10, "Rahbar o'tmish tajribasidan o'rganadi, ammo hayot talab qilsa, eski yo'lni o'zgartiradi; aks holda o'sish bo'lmaydi.", "189–190", 0, 0, 0, 0),
    (11, "Maqsadga yordam bergan narsani saqlash va mustahkamlash, zarar bergan narsani foydaliga aylantirish kerak.", "190", 0, 0, 0, 1),
    (12, "Yaxshi rahbar umumiy manfaatni o'z manfaatidan ustun qo'yadi.", "190", 0, 0, 0, 0),
    (13, "Haqiqatni sevish, yolg'ondan uzoq bo'lish, adolatli bo'lish, ammo qaysar bo'lmaslik kerak.", "187", 0, 0, 0, 0),
]


# Ruscha va inglizcha matn (position -> (ru, en)). Tarjimon yaxshiroq variant bersa - shu yerda yoki bazada almashtiriladi.
TRANSLATIONS = {1: ('Город, объединяющий людей, которые помогают друг другу ради достижения истинного счастья, — это добродетельный город.', 'A city that unites people who help one another to attain true happiness is the virtuous city.'), 2: ('Человек не может жить и достичь совершенства в одиночку: он достигает этого через сообщество, где помогают друг другу.', 'No one can live and reach perfection alone; we get there through a community of mutual help.'), 3: ('Сначала нужно знать цель, затем — дело, которое к ней ведёт, и только потом выполнять это дело.', 'First know the goal, then the work that leads to it, and only then do that work.'), 4: ('Знать цель и тратить силы на другое — неверный путь.', 'Knowing the goal and spending your strength on other things is not the right path.'), 5: ('Мастерство не врождённое: упражнение и опыт превращают его в привычку.', 'Mastery is not inborn: practice and experience turn it into habit.'), 6: ('Обучение учит словом, а воспитание — делом и опытом.', 'Teaching instructs with words; upbringing shapes through practice and experience.'), 7: ('Навык формируется двумя путями: вдохновляющим словом и твёрдым требованием.', 'Skill is built in two ways: by inspiring words and by firm demand.'), 8: ('Умный человек направляет острый ум на доброе дело; тот, кто использует его во зло, не умён, а хитёр.', 'A wise person turns a sharp mind to good work; one who uses it for harm is not wise but cunning.'), 9: ('Тот, кто не может вдохновить других на нужное дело, не может быть руководителем.', 'Whoever cannot inspire others to the work that matters cannot lead.'), 10: ('Руководитель учится на опыте прошлого, но меняет старый путь, когда этого требует жизнь; иначе роста не будет.', 'A leader learns from past experience but changes the old way when life demands it; otherwise there is no growth.'), 11: ('То, что помогло цели, нужно сохранять и укреплять, а то, что навредило, — обращать в пользу.', 'Keep and strengthen what served the goal, and turn what harmed it into something useful.'), 12: ('Хороший руководитель ставит общее благо выше собственного.', 'A good leader puts the common good above their own.'), 13: ('Нужно любить правду, держаться подальше от лжи, быть справедливым, но не упрямым.', 'Love the truth, stay far from lies, be just, but do not be stubborn.')}


def ensure_lines():
    """13 ta qatorni bir marta yuklaydi; bo'sh ruscha/inglizcha matnlarni to'ldiradi (admin o'zgartirgani saqlanadi)."""
    if not db.q1("SELECT id FROM daily_lines LIMIT 1"):
        db.get().executemany("""INSERT INTO daily_lines(position, text_uz, source_page, is_quote, use_morning, monday, friday)
                                VALUES (?,?,?,?,?,?,?)""", LINES)
    for pos, (ru, en) in TRANSLATIONS.items():
        db.get().execute("UPDATE daily_lines SET text_ru=? WHERE position=? AND text_ru=''", (ru, pos))
        db.get().execute("UPDATE daily_lines SET text_en=? WHERE position=? AND text_en=''", (en, pos))
    db.get().commit()


def line(position):
    return db.q1("SELECT * FROM daily_lines WHERE position=? AND active=1", (position,))


def text_of(row, lang="uz"):
    if not row:
        return ""
    return (row[f"text_{lang}"] if lang in ("ru", "en") else "") or row["text_uz"]


def source_of(row, lang="uz"):
    if not row:
        return ""
    p = row["source_page"]
    if row["is_quote"]:
        return {"ru": f"Абу Наср аль-Фараби, «Взгляды жителей добродетельного города», с. {p}",
                "en": f"Abu Nasr al-Farabi, The Virtuous City, p. {p}"}.get(lang, f"{BOOK}, {p}-bet")
    return {"ru": f"По мысли аль-Фараби, с. {p}", "en": f"Based on al-Farabi, p. {p}"}.get(lang, f"Forobiy g'oyasi asosida, {p}-bet")


def morning_line(d):
    """Dushanba - dushanba qatori; boshqa kunlar - ertalabki qatorlar navbat bilan (tasodifiy emas)."""
    if d.weekday() == 0:
        r = db.q1("SELECT * FROM daily_lines WHERE active=1 AND monday=1 ORDER BY position LIMIT 1")
        if r:
            return r
    rows = db.q("SELECT * FROM daily_lines WHERE active=1 AND use_morning=1 AND monday=0 ORDER BY position")
    if not rows:
        return None
    return rows[d.toordinal() % len(rows)]


def friday_line():
    return db.q1("SELECT * FROM daily_lines WHERE active=1 AND friday=1 ORDER BY position LIMIT 1")


# ---------------- Bugungi ish ----------------
def today_counts(user_id, d=None):
    """(bugungi vazifalar, bugungi muddatlar): ochiq vazifalar - muddati bugun yoki o'tib ketgan; muddatlar - aynan bugun."""
    d = (d or db.local_now().date()).isoformat()
    r = db.q1("""SELECT SUM(CASE WHEN due_date <= ? THEN 1 ELSE 0 END) n, SUM(CASE WHEN due_date = ? THEN 1 ELSE 0 END) m
                 FROM tasks WHERE assignee_id=? AND status != 'done' AND due_date IS NOT NULL AND due_date != ''
                 AND archived_at IS NULL""", (d, d, user_id))
    return int((r and r["n"]) or 0), int((r and r["m"]) or 0)


def today_text(u):
    n, m = today_counts(u["id"])
    d = db.local_now().date().isoformat()
    rows = db.q("""SELECT title, due_date FROM tasks WHERE assignee_id=? AND status != 'done' AND archived_at IS NULL AND due_date IS NOT NULL
                   AND due_date != '' AND due_date <= ? ORDER BY due_date, id LIMIT 10""", (u["id"], d))
    out = [f"Bugun: {n} vazifa · {m} muddat"]
    for r in rows:
        mark = "bugun" if r["due_date"] == d else "muddati o'tgan"
        out.append(f"- {r['title'][:80]} ({mark})")
    if not rows:
        out.append("Bugunga muddati yetgan vazifa yo'q.")
    return "\n".join(out)


# ---------------- Hafta ustasi ----------------
def week_of(d=None):
    d = d or db.local_now().date()
    return (d - timedelta(days=d.weekday())).isoformat()


def recognition(week=None):
    return db.q1("""SELECT r.*, u.full_name FROM recognitions r JOIN users u ON u.id=r.user_id WHERE r.week=?""",
                 (week or week_of(),))


def can_pick(u):
    return u is not None and u["role"] in ("admin", "executive", "head")


def pick_open(now=None):
    """Tanlov juma soat 16:00 gacha (sozlama) ochiq."""
    now = now or db.local_now()
    if now.weekday() < 4:
        return True
    if now.weekday() > 4:
        return False
    return now.strftime("%H:%M") < (db.setting("recognition_deadline", "16:00") or "16:00")


def closed_on_time(week=None):
    """Bu hafta (dushanbadan) muddatida yopilgan vazifalar soni."""
    start = week or week_of()
    r = db.q1("""SELECT COUNT(*) c FROM tasks WHERE status='done' AND archived_at IS NULL AND due_date IS NOT NULL AND due_date != ''
                 AND substr(updated_at, 1, 10) >= ? AND substr(updated_at, 1, 10) <= due_date""", (start,))
    return int(r["c"] if r else 0)


# ---------------- Xabarlar ----------------
def morning_text(u, d=None):
    d = d or db.local_now().date()
    name = (u["first_name"] if "first_name" in u.keys() and u["first_name"] else u["full_name"].split(" ")[0])
    ln = morning_line(d)
    n, m = today_counts(u["id"], d)
    parts = [f"Xayrli tong, {name}."]
    if ln:
        parts.append(f"Kun hikmati: {text_of(ln)}\n{source_of(ln)}")
    parts.append(f"Bugun: {n} vazifa · {m} muddat")
    return "\n\n".join(parts)


def friday_text(week=None):
    week = week or week_of()
    parts = ["Hafta yakuni", f"Jamoa bu hafta {closed_on_time(week)} ta vazifani muddatida yopdi."]
    rec = recognition(week)
    if rec:
        dept = f" · {rec['department']}" if rec["department"] else ""
        parts.append(f"Hafta ustasi: {rec['full_name']}{dept}\n{rec['reason']}")
    ln = friday_line()
    if ln:
        parts.append(f"{text_of(ln)}\n{source_of(ln)}")
    return "\n\n".join(parts)


def _recipients():
    return db.q("""SELECT * FROM users WHERE is_active=1 AND tg_linked_at IS NOT NULL AND telegram_chat_id != ''""")


def _due(hhmm, now, until_hours=3):
    """Vaqti keldimi (server qayta ishga tushsa ham kechikkan xabar 3 soatdan keyin yuborilmaydi)."""
    try:
        h, m = (int(x) for x in hhmm.split(":"))
    except ValueError:
        return False
    start = now.replace(hour=h, minute=m, second=0, microsecond=0)
    return start <= now < start + timedelta(hours=until_hours)


def run_due(now=None):
    """Har daqiqada (run.py) chaqiriladi."""
    from . import devices
    devices.expire_old()
    if not telegram.enabled():
        return
    now = now or db.local_now()
    today = now.date()
    days = {int(x) for x in (db.setting("morning_days", "1,2,3,4,5") or "").split(",") if x.strip().isdigit()}
    if today.isoweekday() in days and _due(db.setting("morning_time", "08:30") or "08:30", now):
        btn = telegram.site_button()
        for u in _recipients():
            telegram.send_once(f"morning:{today}:{u['id']}", u["id"], morning_text(u, today), btn)
    if today.weekday() == 4 and _due(db.setting("friday_time", "18:00") or "18:00", now):
        text = friday_text(week_of(today))
        for u in _recipients():
            telegram.send_once(f"friday:{today}:{u['id']}", u["id"], text)

