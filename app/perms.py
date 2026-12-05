"""Ruxsatlar: BARCHA "kim nimani ko'ra oladi" qoidalari shu faylda.

Rollar:
  admin     - hamma narsa (o'qish + yozish + sozlamalar)
  executive - rahbariyat: hamma narsani o'qiydi, loyiha (venture) yaratadi
  head      - bo'lim boshlig'i: faqat o'z bo'limini ko'radi va boshqaradi
  member    - xodim: o'z bo'limi(lari), o'z vazifalari, o'z arizalari
"""
from . import db
from .web import HTTPError

ROLES = ("admin", "executive", "head", "member")


def _col(row, name, default=None):
    """Qatorda ustun bo'lmasligi mumkin (eski so'rov) - xavfsiz o'qish."""
    try:
        v = row[name]
    except (KeyError, IndexError, TypeError):
        return default
    return default if v is None else v


def is_admin(u):
    return u is not None and u["role"] == "admin"


def sees_all(u):
    return u is not None and u["role"] in ("admin", "executive")


def member_dept_ids(u):
    return {r["department_id"] for r in db.q("SELECT department_id FROM memberships WHERE user_id=?", (u["id"],))}


def head_dept_ids(u):
    if u["role"] not in ("head", "admin"):
        return set()
    return {r["department_id"] for r in db.q(
        "SELECT department_id FROM memberships WHERE user_id=? AND is_head=1", (u["id"],))}


def inbox_dept_ids(u):
    """Kelgan arizalarni kim qabul qiladi: boshliq - o'z bo'limi; admin - boshlig'i yo'q bo'limlar ham."""
    ids = set(head_dept_ids(u))
    if is_admin(u):
        ids |= {r["id"] for r in db.q("""SELECT d.id FROM departments d WHERE NOT EXISTS (
                 SELECT 1 FROM memberships m JOIN users x ON x.id=m.user_id WHERE m.department_id=d.id AND m.is_head=1 AND x.is_active=1)""")}
    return ids


def primary_dept(u):
    return db.q1("""SELECT d.* FROM memberships m JOIN departments d ON d.id=m.department_id
                    WHERE m.user_id=? ORDER BY m.is_primary DESC, d.name LIMIT 1""", (u["id"],))


def user_dept_ids(user_id):
    return {r["department_id"] for r in db.q("SELECT department_id FROM memberships WHERE user_id=?", (user_id,))}


# ---------- Bo'limlar ----------
def can_view_department(u, dept_id):
    return sees_all(u) or dept_id in member_dept_ids(u)


def can_manage_department(u, dept_id):
    return is_admin(u) or dept_id in head_dept_ids(u)


def visible_department_ids(u):
    if sees_all(u):
        return {r["id"] for r in db.q("SELECT id FROM departments")}
    return member_dept_ids(u)


# ---------- Xodimlar va HourlyCost ----------
def can_view_user(u, target_id):
    if sees_all(u) or u["id"] == target_id:
        return True
    return bool(member_dept_ids(u) & user_dept_ids(target_id))


def can_view_hourly_cost(u, target_id):
    """Xodim boshqa xodimning soatlik narxini KO'RA OLMAYDI.
    Boshliq - faqat o'zi boshqaradigan bo'lim a'zolarining narxini ko'radi."""
    if sees_all(u) or u["id"] == target_id:
        return True
    return bool(head_dept_ids(u) & user_dept_ids(target_id))


def can_edit_user(u, target=None):
    """Xodim kartasini tahrirlash: asoschi/CEO, COO va M Culture (HR).
    Rahbariyat (admin/executive) kartasini faqat asoschi/CEO o'zgartiradi."""
    if u is None:
        return False
    if target is not None and target["role"] in ("admin", "executive") and not (is_ceo(u) or is_admin(u)):
        return False
    return is_ceo(u) or is_admin(u) or is_coo_any(u) or in_culture(u)


# ---------- Inner Circle: kim nimani ko'radi ----------
CULTURE_CODES = ("culture", "hr")


def dept_codes(u):
    return {r["code"] for r in db.q("SELECT d.code FROM memberships m JOIN departments d ON d.id=m.department_id WHERE m.user_id=?", (u["id"],))}


def is_ceo(u):
    """Founder / CEO: asoschi. Admin - texnik rol: oylik va HR yozuvlarini ko'rmaydi
    (faqat asoschi hali belgilanmagan bo'lsa, tizim egasi sifatida uning o'rnida turadi)."""
    return u is not None and (is_founder(u) or (is_admin(u) and not founder_id()))


def is_coo_any(u):
    from . import perms_v2
    return u is not None and (u["role"] == "executive" or perms_v2.is_coo(u))


def in_culture(u):
    return u is not None and bool(dept_codes(u) & set(CULTURE_CODES))


def in_finance(u):
    return u is not None and "finance" in dept_codes(u)


def in_council(u):
    return u is not None and "office" in dept_codes(u)


def can_add_member(u):
    """Yangi xodim qo'shish: Founder/CEO, COO, M Culture, Chief Officer (bo'lim boshlig'i)."""
    return u is not None and (is_ceo(u) or is_admin(u) or is_coo_any(u) or in_culture(u) or bool(head_dept_ids(u)))


def can_view_salary(u, target_id):
    """Oylik: Founder/CEO, COO, M Culture, Finance - hammaniki; Chief Officer va Dept Manager - o'z bo'limidagilarniki."""
    if u is None:
        return False
    if u["id"] == target_id or is_ceo(u) or is_coo_any(u) or in_culture(u) or in_finance(u):
        return True
    mine = head_dept_ids(u) | (member_dept_ids(u) if is_lead(u) else set())
    return bool(mine & user_dept_ids(target_id))


def can_view_private(u, target_id):
    """Pasport, JSHSHIR (PINFL), to'liq tug'ilgan sana, manzil: Founder/CEO, COO, Council, M Culture, Finance (va o'zi)."""
    return u is not None and (u["id"] == target_id or is_ceo(u) or is_coo_any(u) or in_council(u) or in_culture(u) or in_finance(u))


def can_view_hr_notes(u):
    """Nega qabul qilingan, kuchli/zaif tomonlar, izohlar: faqat Founder/CEO va M Culture."""
    return u is not None and (is_ceo(u) or in_culture(u))


def can_view_work_stats(u, target_id):
    """Ishonchlilik, vazifa sonlari, soatlar: o'zi, boshlig'i/menejeri va yuqori rahbariyat."""
    if u is None:
        return False
    if u["id"] == target_id or sees_all(u) or is_ceo(u) or is_coo_any(u):
        return True
    mine = head_dept_ids(u) | (member_dept_ids(u) if is_lead(u) else set())
    return bool(mine & user_dept_ids(target_id))


def can_delete_request(u):
    """Arizani butunlay o'chirish: faqat Founder/CEO."""
    return is_ceo(u)


# ---------- Vazifalar ----------
def can_view_task(u, t):
    # Shaxsiy vazifa (faqat men): faqat yaratgan/bajaruvchi ko'radi - rahbariyat ham ko'rmaydi
    if _col(t, "visibility") == "private":
        return u["id"] in (t["assignee_id"], t["creator_id"])
    if sees_all(u) or t["assignee_id"] == u["id"] or t["creator_id"] == u["id"]:
        return True
    return t["department_id"] in member_dept_ids(u)


def can_view_venture_secret(u, v):
    """Venture maxfiy ma'lumotlari (parol/akkaunt): faqat asoschi va shu venture menejerlari."""
    if is_founder(u) or is_admin(u):
        return True
    return bool(db.q1("SELECT 1 FROM venture_members WHERE venture_id=? AND user_id=? AND is_manager=1", (v["id"], u["id"])))


def gives_tasks(u):
    """Rahbariyat (CEO), asoschi va admin: istalgan bo'limda vazifa beradi va istalgan xodimga biriktiradi."""
    return sees_all(u) or is_founder(u)


def can_create_task_in(u, dept_id):
    return gives_tasks(u) or dept_id in member_dept_ids(u)


def can_assign_others(u, dept_id):
    return gives_tasks(u) or can_manage_department(u, dept_id)


def can_edit_task(u, t):
    """Tahrirlash va arxivlash: rahbariyat/asoschi/admin, bo'lim boshlig'i yoki vazifani bergan odam."""
    return gives_tasks(u) or can_manage_department(u, t["department_id"]) or t["creator_id"] == u["id"]


# ---------- Vazifa holatlari (Tasks 2.14) ----------
# Ierarxiya: Asoschi > COO (rahbariyat) > Bo'lim boshlig'i (Chief Head) > Lead (Chief Manager) > Xodim
# Ijrochi o'z kartasini faqat shu ustunlarga sura oladi: qabul qildim, qilyapman, bajardim, tekshiruvga
EXEC_TYPES = ("assigned", "acknowledged", "in_progress", "completed", "in_review")
EXEC_STATUSES = ("todo", "in_progress", "review")


def _g(row, key):
    return row[key] if key in row.keys() else None


def level(u):
    """0 asoschi/admin, 1 COO (rahbariyat), 2 bo'lim boshlig'i, 3 Lead, 4 xodim."""
    if u is None:
        return 9
    if u["role"] == "admin" or is_founder(u):
        return 0
    if u["role"] == "executive":
        return 1
    if u["role"] == "head":
        return 2
    return 3 if is_lead(u) else 4


def can_review_task(u, t):
    """Tasdiqlash / tuzatishga qaytarish / tashlash: vazifani bergan, tekshiruvchi (masalan ariza beruvchi)
    yoki ijrochidan yuqoridagi rahbar. Ijrochi o'z ishini o'zi tasdiqlay olmaydi (o'ziga o'zi bergan bo'lmasa)."""
    if u is None:
        return False
    if t["creator_id"] == u["id"] or _g(t, "reviewer_id") == u["id"]:
        return True
    if t["assignee_id"] == u["id"]:
        return False
    if gives_tasks(u) or can_manage_department(u, t["department_id"]):
        return True
    if is_lead(u) and t["department_id"] in member_dept_ids(u):
        a = db.q1("SELECT * FROM users WHERE id=?", (t["assignee_id"],)) if t["assignee_id"] else None
        return a is None or level(a) > 3
    return False


def can_change_task_status(u, t):
    """Kartani surish umuman mumkinmi (ijrochi - faqat o'zinikini)."""
    return can_review_task(u, t) or t["assignee_id"] == u["id"]


def can_see_costs(u, department_id=None):
    """Xarajat (maoshdan hisoblanadi): rahbariyat/asoschi/admin yoki shu bo'lim boshlig'i."""
    return u is not None and (gives_tasks(u) or (department_id is not None and can_manage_department(u, department_id)))


def can_drop_task(u, t):
    """Vazifani tashlash (Dropped): faqat bo'lim boshlig'i va undan yuqori."""
    return u is not None and (gives_tasks(u) or can_manage_department(u, t["department_id"]))


def can_move_task_to(u, t, col_type):
    """Doska ustuni turi bo'yicha: ijrochi - EXEC_TYPES, tasdiqlash/qaytarish - tekshiruvchi, tashlash - boshliq."""
    if col_type == "dropped":
        return can_drop_task(u, t)
    if can_review_task(u, t):
        return True
    return t["assignee_id"] == u["id"] and col_type in EXEC_TYPES


def can_set_task_status(u, t, status):
    """Doskasiz vazifa: ijrochi todo/in_progress/review; "Bajarildi" - faqat tekshiruvchi."""
    if can_review_task(u, t):
        return True
    return t["assignee_id"] == u["id"] and status in EXEC_STATUSES


# ---------- Arizalar (bo'limlararo) ----------
def can_view_request(u, r):
    if sees_all(u) or is_founder(u) or u["id"] in (r["requester_id"], r["assignee_id"]):
        return True
    heads = head_dept_ids(u)
    if r["from_department_id"] in heads or r["to_department_id"] in heads:
        return True
    return r["to_department_id"] in member_dept_ids(u)      # 2.45: qabul qiluvchi bo'lim a'zolari ham ko'radi


def can_create_request_from(u, dept_id):
    return sees_all(u) or dept_id in member_dept_ids(u)


def can_accept_request(u, r):
    """Qabul qilish / rad etish / ijrochi tayinlash - qabul qiluvchi bo'lim boshlig'i.
    Pul so'rovi esa Pul va tasdiqlar orqali (COO yoki Asoschi) hal qilinadi."""
    if "kind" in r.keys() and r["kind"] == "money" and r["status"] == "new":
        return False
    return is_admin(u) or r["to_department_id"] in head_dept_ids(u)


def can_work_request(u, r):
    return r["assignee_id"] == u["id"] or can_accept_request(u, r)


def can_close_request(u, r):
    return is_admin(u) or r["requester_id"] == u["id"] or r["from_department_id"] in head_dept_ids(u)


def can_cancel_request(u, r):
    return r["status"] == "new" and (r["requester_id"] == u["id"] or is_admin(u))


def can_comment_request(u, r):
    return can_view_request(u, r)


# ---------- Vazifa doskalari (Project) ----------
def board_dept_ids(b):
    return {r["department_id"] for r in db.q("SELECT department_id FROM board_departments WHERE board_id=?", (b["id"],))}


def can_view_board(u, b, depts=None):
    """Doskani o'sha bo'limlar a'zolari, muallif, rahbariyat va admin ko'radi."""
    if sees_all(u) or b["creator_id"] == u["id"]:
        return True
    return bool((board_dept_ids(b) if depts is None else depts) & member_dept_ids(u))


def can_create_board(u):
    return u["role"] in ("admin", "executive") or bool(head_dept_ids(u))


def board_dept_choices(u):
    """Doskani qaysi bo'limlarga biriktira oladi: admin/rahbariyat - hammasi, boshliq - o'zi boshqaradiganlari."""
    rows = db.q("SELECT * FROM departments WHERE is_active=1 ORDER BY name")
    if sees_all(u):
        return rows
    heads = head_dept_ids(u)
    return [d for d in rows if d["id"] in heads]


def can_manage_board(u, b, depts=None):
    """Doskani tahrirlash, ustun qo'shish/o'chirish: admin, muallif yoki doska bo'limlaridan birining boshlig'i."""
    if gives_tasks(u) or b["creator_id"] == u["id"] or _g(b, "owner_id") == u["id"]:   # admin, rahbariyat, asoschi, muallif, egasi
        return True
    return bool((board_dept_ids(b) if depts is None else depts) & head_dept_ids(u))


def card_dept_choices(u, depts):
    """Karta qaysi bo'limda ochiladi: doska bo'limlaridan foydalanuvchi a'zo bo'lganlari (admin - hammasi)."""
    return depts if gives_tasks(u) else depts & member_dept_ids(u)


DELETE_WINDOW_MIN = 10


def can_delete_task(u, t):
    """Butunlay o'chirish: muallif - yaratganidan keyin 10 daqiqa ichida; admin - istalgan vaqt, sabab bilan.
    Qolganlarga faqat arxiv (topshirish tarixi va ishonchlilik ma'lumotlari yo'qolmasin)."""
    if u is None:
        return False
    if is_admin(u):
        return True
    return t["creator_id"] == u["id"] and _age_min(t["created_at"]) <= DELETE_WINDOW_MIN


def _age_min(created_at):
    from datetime import datetime
    try:
        a = datetime.fromisoformat((created_at or "")[:19])
        b = datetime.fromisoformat(db.now()[:19])
    except ValueError:
        return 10 ** 6
    return (b - a).total_seconds() / 60


def can_delete_board(u, b):
    """Loyihani o'chirish ham xuddi shunday: muallif 10 daqiqa ichida yoki admin sabab bilan."""
    if u is None:
        return False
    return is_admin(u) or (b["creator_id"] == u["id"] and _age_min(b["created_at"]) <= DELETE_WINDOW_MIN)


def can_money_request(u):
    """Pul so'rovi: faqat bo'lim boshliqlari, Leadlar (Chief Manager) va undan yuqori."""
    return u is not None and level(u) <= 3


# ---------- Ish vaqti va xarajat ----------
def can_view_timelog(u, t):
    if sees_all(u) or t["user_id"] == u["id"]:
        return True
    return t["department_id"] in head_dept_ids(u)


def can_view_timelog_cost(u, t):
    return can_view_hourly_cost(u, t["user_id"])


def can_log_for(u, user_id):
    return u["id"] == user_id or is_admin(u)


# ---------- Loyihalar (Venture) ----------
def can_view_venture(u, v):
    """Loyihani faqat o'z bo'limi ishtirok etayotgan xodim yoki venture a'zosi ko'radi (rahbariyat va admin - hammasini)."""
    if sees_all(u):
        return True
    if db.q1("SELECT 1 FROM venture_members WHERE venture_id=? AND user_id=?", (v["id"], u["id"])):
        return True
    return venture_touches(v, member_dept_ids(u))


def venture_touches(v, dept_ids):
    """Loyihada shu bo'limlardan biri ishtirok etadimi (yetakchi, vazifa, ariza yoki ish vaqti orqali)."""
    if not dept_ids:
        return False
    if v["lead_department_id"] in dept_ids:
        return True
    ids = ",".join(str(int(i)) for i in dept_ids)
    return bool(db.q1(f"""SELECT 1 FROM tasks WHERE venture_id=? AND department_id IN ({ids})
                         UNION SELECT 1 FROM requests WHERE venture_id=? AND (from_department_id IN ({ids}) OR to_department_id IN ({ids}))
                         UNION SELECT 1 FROM timelogs WHERE venture_id=? AND department_id IN ({ids}) LIMIT 1""", (v["id"], v["id"], v["id"])))


def can_manage_ventures(u):
    return sees_all(u)


def venture_cost_scope(u):
    """None = barcha bo'limlar xarajati; set() = hech narsa; {id..} = faqat shu bo'limlar."""
    if sees_all(u):
        return None
    return head_dept_ids(u)


# ---------- Bo'lim tizimlari (portal / SSO) ----------
def can_open_app(u, app):
    """Bo'lim tizimini faqat o'sha bo'lim a'zolari (va admin/rahbariyat) ochadi."""
    if not app["is_active"]:
        return is_admin(u)
    return sees_all(u) or app["department_id"] in member_dept_ids(u)


def app_dept_role(u, dept_id):
    if is_admin(u):
        return "admin"
    if dept_id in head_dept_ids(u):
        return "head"
    if dept_id in member_dept_ids(u):
        return "member"
    return "viewer"


# ---------- Kalendar ----------
def is_founder(u):
    return u is not None and founder_id() == u["id"]


def is_lead(u):
    """III rank - Lead (bo'lim menejeri / jamoa rahbari). Rol jihatidan 'member', lekin o'z bo'limini yuritadi."""
    if u is None or u["role"] != "member":
        return False
    return ("rank" in u.keys()) and u["rank"] == 3


def calendar_unit_ids(u):
    """Kalendarga kimning nomidan yozishi mumkin bo'lgan bo'limlar: boshliq - boshqaradiganlari, Lead - o'z bo'limlari."""
    ids = set(head_dept_ids(u))
    if is_lead(u):
        ids |= member_dept_ids(u)
    return ids


def can_manage_calendar(u):
    """Kalendarga yozish: asoschi, admin, rahbariyat, bo'lim boshliqlari (II) va Leadlar (III). Qolgan xodim faqat ko'radi."""
    return u is not None and (u["role"] in ("admin", "executive", "head") or is_founder(u) or is_lead(u))


def can_mark_past(u):
    """O'tib ketgan kunlar: belgi qo'yish, tahrirlash, o'chirish - faqat asoschi, rahbariyat (CEO) va admin.
    Boshliq va Leadlar o'tgan kunlarga tega olmaydi."""
    return u is not None and (u["role"] in ("admin", "executive") or is_founder(u))


def event_in_past(e):
    """Belgi to'liq o'tib ketganmi: takrorlanmaydigan va sanasi bugundan oldin."""
    return (e["recurrence"] or "none") == "none" and e["event_date"] < db.today()


def can_post_company_wide(u):
    """Butun kompaniya uchun belgi - asoschi, rahbariyat va admin."""
    return sees_all(u) or is_founder(u)


def calendar_dept_choices(u):
    """Belgi qaysi bo'limlarga ko'rsatilishi mumkin: asoschi/rahbariyat/admin - hammasi, boshliq - o'zi boshqaradiganlari."""
    if not can_manage_calendar(u):
        return []
    rows = db.q("SELECT * FROM departments WHERE is_active=1 ORDER BY name")
    if can_post_company_wide(u):
        return rows
    ids = calendar_unit_ids(u)
    return [d for d in rows if d["id"] in ids]


def calendar_venture_choices(u):
    """Qaysi startaplarga (loyihalar): asoschi/rahbariyat/admin - hammasi, boshliq - o'z bo'limi ishtirok etadiganlari."""
    if not can_manage_calendar(u):
        return []
    rows = db.q("SELECT * FROM ventures WHERE status!='archived' ORDER BY name")
    if can_post_company_wide(u):
        return rows
    heads = calendar_unit_ids(u)
    return [v for v in rows if venture_touches(v, heads)]


def event_targets(e):
    """(bo'lim id lari, startap id lari). Eski yozuvlardagi department_id ham bo'lim hisoblanadi."""
    rows = db.q("SELECT department_id, venture_id FROM calendar_targets WHERE event_id=?", (e["id"],))
    depts = {r["department_id"] for r in rows if r["department_id"]}
    if e["department_id"]:
        depts.add(e["department_id"])
    return depts, {r["venture_id"] for r in rows if r["venture_id"]}


def event_reaches(user, e, targets=None):
    """Belgi shu odamga qaratilganmi (bildirishnoma, davomatdagi dam olish kunlari). Rahbariyat imtiyozi hisobga olinmaydi."""
    if e["audience"] == "private":
        return e["creator_id"] == user["id"]
    if e["audience"] != "chosen":
        return True
    depts, vens = targets or event_targets(e)
    mine = member_dept_ids(user)
    if depts & mine:
        return True
    for vid in vens:
        v = db.q1("SELECT * FROM ventures WHERE id=?", (vid,))
        if v and venture_touches(v, mine):
            return True
    return False


def can_view_event(u, e, targets=None):
    """Muallif - har doim; "faqat o'zim" - faqat muallif; rahbariyat/admin - qolgan hammasini; boshqalar - o'zlariga qaratilganini."""
    if e["creator_id"] == u["id"]:
        return True
    if e["audience"] == "private":
        return False
    return sees_all(u) or event_reaches(u, e, targets)


def can_manage_event_attendance(u, e, targets=None):
    """Tadbir davomatini ko'rish va belgilash: asoschi, rahbariyat (CEO), admin, belgi muallifi,
    tanlangan bo'limlar boshliqlari va ruxsat berilgan odamlar. Boshqalar faqat o'z holatini ko'radi."""
    if not e["track_attendance"] or not can_view_event(u, e, targets):
        return False
    if sees_all(u) or is_founder(u) or e["creator_id"] == u["id"]:
        return True
    if db.q1("SELECT 1 FROM event_viewers WHERE event_id=? AND user_id=?", (e["id"], u["id"])):
        return True
    depts, _ = targets or event_targets(e)
    return e["audience"] == "chosen" and bool(depts & calendar_unit_ids(u))


def can_edit_event(u, e, targets=None):
    """Tahrirlash va o'chirish. O'tib ketgan belgilar - faqat asoschi, rahbariyat va admin (can_mark_past)."""
    if not can_manage_calendar(u) or not can_view_event(u, e, targets):
        return False
    if event_in_past(e) and not can_mark_past(u):
        return False
    if is_admin(u) or is_founder(u) or u["role"] == "executive" or e["creator_id"] == u["id"]:
        return True
    if e["audience"] != "chosen":
        return False
    depts, vens = targets or event_targets(e)
    return bool(depts) and not vens and depts <= calendar_unit_ids(u)


# ---------- Messenger (xodimlar haqida fikr, rahbarlarga xabar, SOS) ----------
def founder_id():
    email = (db.setting("founder_email", "") or "").strip().lower()
    r = db.q1("SELECT id FROM users WHERE lower(email)=? AND is_active=1", (email,)) if email else None
    return r["id"] if r else None


def receives_feedback(u):
    """Kelgan fikrlar sahifasi: boshliqlar, rahbariyat, admin, asoschi va unga xabar yozilgan har kim."""
    if u["role"] in ("admin", "executive", "head") or founder_id() == u["id"]:
        return True
    return bool(db.q1("SELECT 1 FROM feedback WHERE recipient_id=? LIMIT 1", (u["id"],)))


def can_view_feedback(u, f):
    """Fikr haqida yozilgan xodim uni ko'rmaydi. Bo'lim fikri - o'sha bo'lim boshlig'i, rahbariyat va adminga.
    Rahbarga xabar va SOS - faqat qabul qiluvchiga. Muallif o'zi yozganini ko'radi (anonim bo'lmasa)."""
    if f["author_id"] is not None and f["author_id"] == u["id"]:
        return True
    if f["kind"] == "dept":
        if f["about_user_id"] == u["id"]:
            return False
        return sees_all(u) or f["department_id"] in head_dept_ids(u)
    if f["kind"] == "sos" and u["role"] == "executive":
        return True                                   # SOS bir vaqtda asoschi va COO'ga
    return f["recipient_id"] == u["id"]


def feedback_unread(u):
    heads = ",".join(str(i) for i in head_dept_ids(u)) or "0"
    dept_cond = "1" if sees_all(u) else f"department_id IN ({heads})"
    return db.q1(f"""SELECT COUNT(*) c FROM feedback WHERE
                     ((kind='dept' AND {dept_cond} AND COALESCE(about_user_id,0)!=:u) OR recipient_id=:u)
                     AND COALESCE(author_id,0)!=:u
                     AND id NOT IN (SELECT feedback_id FROM feedback_reads WHERE user_id=:u)
                     AND id NOT IN (SELECT feedback_id FROM feedback_hidden WHERE user_id=:u)""", {"u": u["id"]})["c"]


# ---------- Davomat (Attendance) ----------
def manages_attendance(u):
    """Jamoa davomati va so'rovlar: boshliq, rahbariyat, admin."""
    return u["role"] in ("admin", "executive") or bool(head_dept_ids(u))


def can_view_attendance(u, target_id):
    if u["id"] == target_id or sees_all(u):
        return True
    return bool(head_dept_ids(u) & user_dept_ids(target_id))


def can_manage_attendance(u, target_id):
    """Kunni belgilash va so'rovni tasdiqlash: admin yoki xodim bo'limining boshlig'i (o'zinikini emas).
    Rahbariyat faqat ko'radi. Boshliqning o'z so'rovlarini admin tasdiqlaydi."""
    if u["id"] == target_id:
        return False
    if is_admin(u):
        return True
    return bool(head_dept_ids(u) & user_dept_ids(target_id))


# ---------- Ro'yxatdan o'tish arizalari ----------
def can_review_signups(u):
    """Arizalar sahifasi: admin (hammasi) va bo'lim boshliqlari (o'z bo'limini tanlaganlar)."""
    return is_admin(u) or bool(head_dept_ids(u))


def can_review_signup(u, s):
    if is_admin(u):
        return True
    return s["department_id"] is not None and s["department_id"] in head_dept_ids(u)


# ---------- Admin panel ----------
def can_admin_panel(u):
    return is_admin(u)


def require(cond):
    if not cond:
        raise HTTPError(403)
