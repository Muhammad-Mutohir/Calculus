"""Ma'lumotlar bazasi: SQLite sxemasi, ulanish va yordamchi funksiyalar."""
import json
import os
import re
import sqlite3
import threading
from datetime import datetime, timedelta, timezone

from . import config

BASE_DIR = config.BASE_DIR
DB_PATH = config.get("MOS_DB") or os.path.join(BASE_DIR, "data", "mos.sqlite3")

SCHEMA = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS departments (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    subdomain TEXT NOT NULL UNIQUE,
    color TEXT NOT NULL DEFAULT '#0061fe',
    logo TEXT,
    description TEXT DEFAULT '',
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY,
    full_name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    phone TEXT DEFAULT '',
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('admin','executive','head','member')),
    hourly_cost REAL NOT NULL DEFAULT 0,
    lang TEXT NOT NULL DEFAULT 'uz',
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);

-- Har bir xodim 1 ta asosiy (is_primary=1) va ixtiyoriy 2-bo'limga a'zo bo'ladi.
CREATE TABLE IF NOT EXISTS memberships (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    department_id INTEGER NOT NULL REFERENCES departments(id) ON DELETE CASCADE,
    is_primary INTEGER NOT NULL DEFAULT 0,
    is_head INTEGER NOT NULL DEFAULT 0,
    UNIQUE (user_id, department_id)
);

CREATE TABLE IF NOT EXISTS ventures (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    description TEXT DEFAULT '',
    status TEXT NOT NULL DEFAULT 'active',
    budget REAL NOT NULL DEFAULT 0,
    start_date TEXT,
    end_date TEXT,
    lead_department_id INTEGER REFERENCES departments(id),
    logo TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY,
    title TEXT NOT NULL,
    description TEXT DEFAULT '',
    department_id INTEGER NOT NULL REFERENCES departments(id),
    venture_id INTEGER REFERENCES ventures(id),
    assignee_id INTEGER REFERENCES users(id),
    creator_id INTEGER REFERENCES users(id),
    request_id INTEGER,
    status TEXT NOT NULL DEFAULT 'todo',
    priority TEXT NOT NULL DEFAULT 'normal',
    due_date TEXT,
    estimated_hours REAL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

-- Bo'limlararo ariza: bir bo'lim boshqasidan biror narsa so'raydi.
CREATE TABLE IF NOT EXISTS requests (
    id INTEGER PRIMARY KEY,
    number TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    description TEXT DEFAULT '',
    from_department_id INTEGER NOT NULL REFERENCES departments(id),
    to_department_id INTEGER NOT NULL REFERENCES departments(id),
    requester_id INTEGER NOT NULL REFERENCES users(id),
    venture_id INTEGER REFERENCES ventures(id),
    priority TEXT NOT NULL DEFAULT 'normal',
    due_date TEXT,
    status TEXT NOT NULL DEFAULT 'new',
    assignee_id INTEGER REFERENCES users(id),
    task_id INTEGER REFERENCES tasks(id),
    reject_reason TEXT DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    closed_at TEXT
);

CREATE TABLE IF NOT EXISTS request_comments (
    id INTEGER PRIMARY KEY,
    request_id INTEGER NOT NULL REFERENCES requests(id) ON DELETE CASCADE,
    author_id INTEGER NOT NULL REFERENCES users(id),
    body TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS timelogs (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id),
    department_id INTEGER NOT NULL REFERENCES departments(id),
    venture_id INTEGER REFERENCES ventures(id),
    task_id INTEGER REFERENCES tasks(id),
    work_date TEXT NOT NULL,
    hours REAL NOT NULL,
    note TEXT DEFAULT '',
    cost REAL NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS notifications (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    text TEXT NOT NULL,
    link TEXT DEFAULT '',
    is_read INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY,
    actor_id INTEGER,
    entity TEXT NOT NULL,
    entity_id INTEGER,
    before_json TEXT,
    after_json TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS translations (
    key TEXT PRIMARY KEY,
    uz TEXT NOT NULL DEFAULT '',
    ru TEXT NOT NULL DEFAULT '',
    en TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL DEFAULT '',
    description TEXT DEFAULT ''
);

-- Bo'limlarning o'z ichki tizimlari (masalan os.falco.uz dagi Falco OS).
-- M OS ulardan portal sifatida foydalanadi: bir marta kirish (SSO) bilan ochiladi.
CREATE TABLE IF NOT EXISTS dept_apps (
    id INTEGER PRIMARY KEY,
    department_id INTEGER NOT NULL REFERENCES departments(id) ON DELETE CASCADE,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    url TEXT NOT NULL,
    sso_path TEXT NOT NULL DEFAULT '/sso',
    sso_enabled INTEGER NOT NULL DEFAULT 1,
    sso_secret TEXT NOT NULL,
    description TEXT DEFAULT '',
    logo TEXT,
    migration_status TEXT NOT NULL DEFAULT 'external',
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);

-- Parol tanlab buzishdan himoya: noto'g'ri urinishlar
CREATE TABLE IF NOT EXISTS login_attempts (
    key TEXT PRIMARY KEY,
    fails INTEGER NOT NULL DEFAULT 0,
    first_at REAL NOT NULL,
    locked_until REAL NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS sso_used (
    jti TEXT PRIMARY KEY,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
    token TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    csrf TEXT NOT NULL,
    expires_at TEXT NOT NULL
);

-- Kalendar: muhim kunlar, izoh va topshiriqlar.
-- audience: company (hammaga) | chosen (calendar_targets dagi bo'lim/startaplarga) | private (faqat muallifga).
-- department_id - eski yozuvlar bilan moslik uchun: chosen bo'lsa birinchi tanlangan bo'lim (u ham target hisoblanadi).
-- recurrence: none | monthly | yearly (event_date - birinchi sana).
CREATE TABLE IF NOT EXISTS calendar_events (
    id INTEGER PRIMARY KEY,
    title TEXT NOT NULL,
    description TEXT DEFAULT '',
    event_date TEXT NOT NULL,
    kind TEXT NOT NULL DEFAULT 'important',
    department_id INTEGER REFERENCES departments(id) ON DELETE CASCADE,
    creator_id INTEGER REFERENCES users(id),
    audience TEXT NOT NULL DEFAULT 'company',
    recurrence TEXT NOT NULL DEFAULT 'none',
    link TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS calendar_targets (
    event_id INTEGER NOT NULL REFERENCES calendar_events(id) ON DELETE CASCADE,
    department_id INTEGER REFERENCES departments(id) ON DELETE CASCADE,
    venture_id INTEGER REFERENCES ventures(id) ON DELETE CASCADE,
    CHECK ((department_id IS NULL) != (venture_id IS NULL))
);

-- Messenger: xodim haqida fikr (dept), rahbarga xabar (message), asoschiga SOS (sos).
-- Anonim bo'lsa author_id NULL - muallif hech qayerda saqlanmaydi.
CREATE TABLE IF NOT EXISTS feedback (
    id INTEGER PRIMARY KEY,
    kind TEXT NOT NULL CHECK (kind IN ('dept','message','sos')),
    author_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    department_id INTEGER REFERENCES departments(id) ON DELETE CASCADE,
    about_user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
    recipient_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
    sentiment TEXT,
    body TEXT NOT NULL,
    is_anonymous INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS feedback_reads (
    feedback_id INTEGER NOT NULL REFERENCES feedback(id) ON DELETE CASCADE,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    read_at TEXT NOT NULL,
    PRIMARY KEY (feedback_id, user_id)
);

-- 2.45 Messenger v2: so'rov tarixi (faqat qo'shiladi, o'zgartirilmaydi)
CREATE TABLE IF NOT EXISTS request_events (
    id INTEGER PRIMARY KEY,
    request_id INTEGER NOT NULL REFERENCES requests(id) ON DELETE CASCADE,
    actor_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    type TEXT NOT NULL,
    from_stage TEXT,
    to_stage TEXT,
    data TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_request_events_req ON request_events(request_id);

-- Xabarni o'z ro'yxatidan olib tashlash (faqat shu foydalanuvchi uchun yashiriladi, boshqalarda qoladi)
CREATE TABLE IF NOT EXISTS feedback_hidden (
    feedback_id INTEGER NOT NULL REFERENCES feedback(id) ON DELETE CASCADE,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    hidden_at TEXT NOT NULL,
    PRIMARY KEY (feedback_id, user_id)
);

-- Davomat: xodimning har bir kuni (bitta yozuv). status: present, late, wfh, absent, leave
CREATE TABLE IF NOT EXISTS attendance (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    work_date TEXT NOT NULL,
    status TEXT NOT NULL,
    come_time TEXT,
    leave_time TEXT,
    hours REAL NOT NULL DEFAULT 0,
    comment TEXT DEFAULT '',
    updated_by INTEGER REFERENCES users(id),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (user_id, work_date)
);

-- Davomat so'rovlari: vaqtni tuzatish, uydan ishlash, ruxsat, ortiqcha ish. Boshliq tasdiqlaydi.
CREATE TABLE IF NOT EXISTS attendance_requests (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    work_date TEXT NOT NULL,
    type TEXT NOT NULL,
    come_time TEXT,
    leave_time TEXT,
    comment TEXT DEFAULT '',
    status TEXT NOT NULL DEFAULT 'pending',
    reviewer_id INTEGER REFERENCES users(id),
    review_note TEXT DEFAULT '',
    created_at TEXT NOT NULL,
    reviewed_at TEXT
);

-- Ro'yxatdan o'tish arizalari: admin yoki tanlangan bo'lim boshlig'i tasdiqlagach xodim (users) yaratiladi.
-- Ariza ko'rib chiqilgach parol xeshi bu yerdan o'chiriladi.
CREATE TABLE IF NOT EXISTS signups (
    id INTEGER PRIMARY KEY,
    full_name TEXT NOT NULL,
    email TEXT NOT NULL,
    phone TEXT DEFAULT '',
    department_id INTEGER REFERENCES departments(id) ON DELETE SET NULL,
    password_hash TEXT NOT NULL DEFAULT '',
    lang TEXT NOT NULL DEFAULT 'uz',
    ip TEXT DEFAULT '',
    user_agent TEXT DEFAULT '',
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','approved','rejected')),
    reviewer_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    review_note TEXT DEFAULT '',
    user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL,
    reviewed_at TEXT
);

-- Vazifalar doskalari (prototipdagi "Project"): bo'limlarga biriktiriladi, ichida ustunlar va kartalar (tasks).
CREATE TABLE IF NOT EXISTS boards (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    description TEXT DEFAULT '',
    deadline TEXT,
    color TEXT NOT NULL DEFAULT '#0061fe',
    creator_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS board_departments (
    board_id INTEGER NOT NULL REFERENCES boards(id) ON DELETE CASCADE,
    department_id INTEGER NOT NULL REFERENCES departments(id) ON DELETE CASCADE,
    PRIMARY KEY (board_id, department_id)
);

-- type: assigned, acknowledged, in_progress, completed, in_review, return_fixes, dropped, approved
CREATE TABLE IF NOT EXISTS board_columns (
    id INTEGER PRIMARY KEY,
    board_id INTEGER NOT NULL REFERENCES boards(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    type TEXT NOT NULL,
    position INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

-- Yuklangan fayllar (loyiha muqovasi, karta va kalendar belgisining rasmi/fayllari).
-- Diskda data/uploads/<token> nomi bilan; asl nom faqat ko'rsatish va yuklab olish uchun.
CREATE TABLE IF NOT EXISTS attachments (
    id INTEGER PRIMARY KEY,
    token TEXT NOT NULL UNIQUE,
    entity TEXT NOT NULL CHECK (entity IN ('board','task','event','column')),
    entity_id INTEGER NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('image','file')),
    filename TEXT NOT NULL,
    mime TEXT NOT NULL,
    size INTEGER NOT NULL,
    sha256 TEXT NOT NULL,
    uploader_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL
);

-- Kalendar belgisining foydalanuvchi qo'shgan turlari ("Tug'ilgan kun", "Treninig" ...). Belgida kind = 'c:<id>'.
CREATE TABLE IF NOT EXISTS event_kinds (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE COLLATE NOCASE,
    color TEXT NOT NULL,
    creator_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL
);

-- Tadbir davomati: kalendar belgisiga kim keldi / kelmadi (takrorlanadigan belgida har sana alohida).
CREATE TABLE IF NOT EXISTS event_attendance (
    event_id INTEGER NOT NULL REFERENCES calendar_events(id) ON DELETE CASCADE,
    occ_date TEXT NOT NULL,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    status TEXT NOT NULL CHECK (status IN ('present','late','absent','excused')),
    marked_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    marked_at TEXT NOT NULL,
    PRIMARY KEY (event_id, occ_date, user_id)
);

-- Davomatni ko'rish huquqi berilgan odamlar (rahbariyat, muallif va boshliqlardan tashqari)
CREATE TABLE IF NOT EXISTS event_viewers (
    event_id INTEGER NOT NULL REFERENCES calendar_events(id) ON DELETE CASCADE,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    PRIMARY KEY (event_id, user_id)
);

-- Yuborilgan eslatmalar (bir xil eslatma ikki marta ketmasin)
CREATE TABLE IF NOT EXISTS reminders_sent (
    key TEXT PRIMARY KEY,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS ix_attach_ent ON attachments(entity, entity_id);
CREATE INDEX IF NOT EXISTS ix_bcol_board ON board_columns(board_id, position);
CREATE INDEX IF NOT EXISTS ix_signup_st ON signups(status, department_id);
CREATE INDEX IF NOT EXISTS ix_att_user ON attendance(user_id, work_date);
CREATE INDEX IF NOT EXISTS ix_attreq_st ON attendance_requests(status);
CREATE INDEX IF NOT EXISTS ix_fb_dept ON feedback(department_id);
CREATE INDEX IF NOT EXISTS ix_fb_rcpt ON feedback(recipient_id);
CREATE INDEX IF NOT EXISTS ix_cal_date ON calendar_events(event_date);
CREATE INDEX IF NOT EXISTS ix_caltgt_ev ON calendar_targets(event_id);
CREATE INDEX IF NOT EXISTS ix_tasks_dept ON tasks(department_id);
CREATE INDEX IF NOT EXISTS ix_req_to ON requests(to_department_id);
CREATE INDEX IF NOT EXISTS ix_req_from ON requests(from_department_id);
CREATE INDEX IF NOT EXISTS ix_time_user ON timelogs(user_id);
CREATE INDEX IF NOT EXISTS ix_notif_user ON notifications(user_id, is_read);
"""

_local = threading.local()

# Kompaniya vaqti: server qaysi mintaqada ishlashidan qat'i nazar (VPS odatda UTC'da) barcha vaqtlar shu mintaqada.
DEFAULT_TZ = "Asia/Tashkent"
_FALLBACK_TZ = timezone(timedelta(hours=5), "UTC+05:00")  # O'zbekiston: yozgi vaqt yo'q
_OFFSET_RX = re.compile(r"^(?:UTC|GMT)?\s*([+-])(\d{1,2})(?::?(\d{2}))?$")
_tz_cache = {}


def _parse_tz(name):
    """'Asia/Tashkent', '+05:00', 'UTC+5' -> tzinfo. Topilmasa (masalan Windows'da tzdata yo'q) - UTC+05:00."""
    if name.upper() in ("UTC", "GMT", "Z"):
        return timezone.utc
    m = _OFFSET_RX.match(name.upper())
    if m:
        h, mi = int(m.group(2)), int(m.group(3) or 0)
        if h <= 14 and mi < 60:
            delta = timedelta(hours=h, minutes=mi)
            return timezone(-delta if m.group(1) == "-" else delta)
        return _FALLBACK_TZ
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo(name)
    except (ImportError, KeyError, ValueError, OSError):
        return _FALLBACK_TZ


def company_tz():
    try:
        name = (setting("timezone", DEFAULT_TZ) or DEFAULT_TZ).strip()
    except sqlite3.Error:  # sozlamalar jadvali hali yo'q
        name = DEFAULT_TZ
    tz = _tz_cache.get(name)
    if tz is None:
        tz = _tz_cache[name] = _parse_tz(name)
    return tz


def local_now():
    """Kompaniya mintaqasidagi joriy vaqt (naive datetime - bazadagi matnli vaqtlar bilan solishtirish uchun)."""
    return datetime.now(company_tz()).replace(tzinfo=None)


def now():
    return local_now().strftime("%Y-%m-%d %H:%M:%S")


def today():
    return local_now().strftime("%Y-%m-%d")


def connect(path=None):
    path = path or DB_PATH
    os.makedirs(os.path.dirname(path), exist_ok=True)
    conn = sqlite3.connect(path, timeout=15, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA busy_timeout = 15000")
    return conn


def get():
    """Har bir oqim (thread) uchun alohida ulanish."""
    conn = getattr(_local, "conn", None)
    if conn is None or getattr(_local, "path", None) != DB_PATH:
        conn = connect()
        _local.conn = conn
        _local.path = DB_PATH
    return conn


def set_path(path):
    global DB_PATH
    DB_PATH = path
    _local.conn = None


# ===== v2: daromad mashinasi (savdo, retainer, pul, tasdiq, o'rinlar, KPI, qarorlar, hisobotlar) =====
SCHEMA_V2 = """
CREATE TABLE IF NOT EXISTS clients (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    contacts TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'active',
    notes TEXT NOT NULL DEFAULT '',
    owner_id INTEGER REFERENCES users(id),
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS packages (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    offer TEXT NOT NULL,
    price REAL NOT NULL DEFAULT 0,
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS leads (
    id INTEGER PRIMARY KEY,
    source TEXT NOT NULL,
    contact TEXT NOT NULL,
    need TEXT NOT NULL DEFAULT '',
    owner_id INTEGER REFERENCES users(id),
    stage TEXT NOT NULL DEFAULT 'new',
    value REAL NOT NULL DEFAULT 0,
    deal_id INTEGER,
    unit_id INTEGER REFERENCES departments(id),
    created_by INTEGER REFERENCES users(id),
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS deals (
    id INTEGER PRIMARY KEY,
    title TEXT NOT NULL,
    client_id INTEGER REFERENCES clients(id),
    offer TEXT NOT NULL,
    package_id INTEGER REFERENCES packages(id),
    value REAL NOT NULL DEFAULT 0,
    discount_pct REAL NOT NULL DEFAULT 0,
    margin_pct REAL NOT NULL DEFAULT 0,
    stage TEXT NOT NULL DEFAULT 'new',
    close_date TEXT,
    owner_id INTEGER REFERENCES users(id),
    unit_id INTEGER REFERENCES departments(id),
    approval_id INTEGER,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS retainers (
    id INTEGER PRIMARY KEY,
    client_id INTEGER NOT NULL REFERENCES clients(id),
    monthly_fee REAL NOT NULL DEFAULT 0,
    start_date TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'active',
    stop_date TEXT,
    profit_share_pct REAL NOT NULL DEFAULT 0,
    deal_id INTEGER REFERENCES deals(id),
    owner_id INTEGER REFERENCES users(id),
    notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS invoices (
    id INTEGER PRIMARY KEY,
    retainer_id INTEGER NOT NULL REFERENCES retainers(id),
    month TEXT NOT NULL,
    amount REAL NOT NULL,
    status TEXT NOT NULL DEFAULT 'issued',
    transaction_id INTEGER,
    created_at TEXT NOT NULL,
    UNIQUE(retainer_id, month)
);
CREATE TABLE IF NOT EXISTS approvals (
    id INTEGER PRIMARY KEY,
    kind TEXT NOT NULL,
    amount REAL NOT NULL DEFAULT 0,
    title TEXT NOT NULL,
    requested_by INTEGER REFERENCES users(id),
    approver TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    note TEXT NOT NULL DEFAULT '',
    decided_by INTEGER REFERENCES users(id),
    decided_at TEXT,
    entity TEXT NOT NULL DEFAULT '',
    entity_id INTEGER,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS transactions (
    id INTEGER PRIMARY KEY,
    direction TEXT NOT NULL,
    amount REAL NOT NULL,
    unit_id INTEGER REFERENCES departments(id),
    venture_id INTEGER REFERENCES ventures(id),
    category TEXT NOT NULL,
    method TEXT NOT NULL,
    tx_date TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'posted',
    approval_id INTEGER REFERENCES approvals(id),
    client_id INTEGER REFERENCES clients(id),
    deal_id INTEGER REFERENCES deals(id),
    retainer_id INTEGER REFERENCES retainers(id),
    created_by INTEGER REFERENCES users(id),
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS seats (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    rank INTEGER,
    unit_id INTEGER REFERENCES departments(id),
    mission TEXT NOT NULL DEFAULT '',
    north_star TEXT NOT NULL DEFAULT '',
    target TEXT NOT NULL DEFAULT '',
    decision_rights TEXT NOT NULL DEFAULT '',
    approval_limit REAL NOT NULL DEFAULT 0,
    owner_id INTEGER REFERENCES users(id),
    backup_id INTEGER REFERENCES users(id),
    status TEXT NOT NULL DEFAULT 'vacant',
    reports_to_id INTEGER REFERENCES seats(id),
    is_sales INTEGER NOT NULL DEFAULT 0,
    position INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS seat_roles (
    id INTEGER PRIMARY KEY,
    seat_id INTEGER NOT NULL REFERENCES seats(id) ON DELETE CASCADE,
    role_name TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS kpis (
    id INTEGER PRIMARY KEY,
    seat_id INTEGER NOT NULL REFERENCES seats(id) ON DELETE CASCADE,
    period TEXT NOT NULL,
    target REAL NOT NULL,
    actual REAL NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    UNIQUE(seat_id, period)
);
CREATE TABLE IF NOT EXISTS decisions (
    id INTEGER PRIMARY KEY,
    text TEXT NOT NULL,
    decided_by INTEGER REFERENCES users(id),
    decided_on TEXT NOT NULL,
    approval_id INTEGER REFERENCES approvals(id),
    created_by INTEGER REFERENCES users(id),
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS report_forms (
    id INTEGER PRIMARY KEY,
    kind TEXT NOT NULL,
    user_id INTEGER NOT NULL REFERENCES users(id),
    period TEXT NOT NULL,
    body TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE(kind, user_id, period)
);
CREATE TABLE IF NOT EXISTS month_closes (
    month TEXT PRIMARY KEY,
    closed_by INTEGER REFERENCES users(id),
    closed_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS venture_reviews (
    id INTEGER PRIMARY KEY,
    venture_id INTEGER NOT NULL REFERENCES ventures(id) ON DELETE CASCADE,
    reviewed_on TEXT NOT NULL,
    result TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    reviewed_by INTEGER REFERENCES users(id),
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS tg_sent (
    key TEXT PRIMARY KEY,
    sent_at TEXT NOT NULL
);
-- Telegram'ni ulash: bir martalik havola (saytda bosiladi -> botda /start <token>). Token o'zi emas, xeshi saqlanadi.
CREATE TABLE IF NOT EXISTS tg_links (
    token_hash TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    expires_at REAL NOT NULL
);
-- MOS 2.0: qurilmalar. Brauzer cookie'sidagi tasodifiy token (xeshi) - qurilma. Bitta brauzerda bir nechta xodim bo'lsa,
-- har biriga alohida yozuv. Tasdiqlangan qurilma 7 kun Telegram so'rovisiz kiradi (trusted_until).
CREATE TABLE IF NOT EXISTS devices (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    token_hash TEXT NOT NULL,
    label TEXT NOT NULL DEFAULT '',
    user_agent TEXT NOT NULL DEFAULT '',
    ip TEXT NOT NULL DEFAULT '',
    city TEXT NOT NULL DEFAULT '',
    first_seen TEXT NOT NULL,
    last_seen TEXT NOT NULL,
    approved_at TEXT,
    trusted_until REAL NOT NULL DEFAULT 0,
    revoked_at TEXT,
    UNIQUE (token_hash, user_id)
);
-- Kirish so'rovi: parol to'g'ri, qurilma yangi -> botga Tasdiqlash so'rovi (raqamni moslashtirish bilan). 2 daqiqa yashaydi.
CREATE TABLE IF NOT EXISTS login_requests (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    device_id INTEGER NOT NULL REFERENCES devices(id) ON DELETE CASCADE,
    ticket_hash TEXT NOT NULL UNIQUE,
    number INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','approved','denied','rejected','expired','used')),
    created_at REAL NOT NULL,
    decided_at REAL,
    ip TEXT NOT NULL DEFAULT '',
    city TEXT NOT NULL DEFAULT '',
    device_label TEXT NOT NULL DEFAULT '',
    next_url TEXT NOT NULL DEFAULT '/',
    chat_id TEXT NOT NULL DEFAULT '',
    message_id INTEGER
);
-- Forobiy kutubxonasi: kunlik qatorlar (faqat tasdiqlangan qatorlar, tartib bilan; tasodifiy yoki AI matn emas)
CREATE TABLE IF NOT EXISTS daily_lines (
    id INTEGER PRIMARY KEY,
    position INTEGER NOT NULL UNIQUE,
    text_uz TEXT NOT NULL,
    text_ru TEXT NOT NULL DEFAULT '',
    text_en TEXT NOT NULL DEFAULT '',
    source_page TEXT NOT NULL DEFAULT '',
    is_quote INTEGER NOT NULL DEFAULT 0,
    use_morning INTEGER NOT NULL DEFAULT 0,
    monday INTEGER NOT NULL DEFAULT 0,
    friday INTEGER NOT NULL DEFAULT 0,
    active INTEGER NOT NULL DEFAULT 1
);
-- "Hafta ustasi": haftasiga bittasi (week = dushanba sanasi), juma 16:00 gacha tanlanadi
CREATE TABLE IF NOT EXISTS recognitions (
    id INTEGER PRIMARY KEY,
    week TEXT NOT NULL UNIQUE,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    department TEXT NOT NULL DEFAULT '',
    reason TEXT NOT NULL,
    picked_by INTEGER REFERENCES users(id),
    created_at TEXT NOT NULL
);
-- Telegram orqali yuboriladigan bir martalik kodlar: parolni tiklash (reset) va 2 bosqichli kirish (login).
-- ticket - brauzer cookie'sidagi tasodifiy kalit (kod faqat shu brauzerda, faqat shu foydalanuvchi uchun ishlaydi).
-- Fozil rank tarixi: kim, qachon, nima uchun (dalil - bog'langan vazifalar). Ustoz/Fozil - asoschi tasdiqlaydi.
CREATE TABLE IF NOT EXISTS rank_history (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    from_rank INTEGER NOT NULL,
    to_rank INTEGER NOT NULL,
    reason TEXT NOT NULL,
    evidence TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'approved',
    proposed_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    decided_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    decided_at TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_rank_hist ON rank_history(user_id, id);

-- Vazifa ichidagi checklist: kichik qadamlar (qoidasiz, bildirishnomasiz)
CREATE TABLE IF NOT EXISTS task_checklist (
    id INTEGER PRIMARY KEY,
    task_id INTEGER NOT NULL,
    body TEXT NOT NULL,
    done INTEGER NOT NULL DEFAULT 0,
    position INTEGER NOT NULL DEFAULT 0,
    created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    done_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    done_at TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_checklist ON task_checklist(task_id, position);

-- Bottleneck sikli: hozir kompaniyani nima to'xtatib turibdi (Asoschi/COO yuritadi)
CREATE TABLE IF NOT EXISTS bottlenecks (
    id INTEGER PRIMARY KEY,
    title TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    owner_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    status TEXT NOT NULL DEFAULT 'open',
    started_at TEXT NOT NULL,
    resolved_at TEXT,
    resolution TEXT NOT NULL DEFAULT '',
    created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS job_runs (
    key TEXT PRIMARY KEY,
    ran_at TEXT NOT NULL
);

-- Vazifa tarixi: qaytarish/tashlash sababi, topshirishda soat, admin o'chirish sababi
CREATE TABLE IF NOT EXISTS task_notes (
    id INTEGER PRIMARY KEY,
    task_id INTEGER NOT NULL,
    author_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    kind TEXT NOT NULL,
    body TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_task_notes ON task_notes(task_id, id);

-- Founder Time Ledger: FAQAT asoschi ko'radi (app/ledger.py). Boshqa hech qayerda ishlatilmaydi.
CREATE TABLE IF NOT EXISTS ledger_config (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS ledger_labels (
    event_id INTEGER PRIMARY KEY REFERENCES calendar_events(id) ON DELETE CASCADE,
    bucket TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS ledger_touches (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    minutes INTEGER NOT NULL CHECK (minutes BETWEEN 1 AND 1440),
    what TEXT NOT NULL,
    ended_at TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_ledger_touch ON ledger_touches(user_id, ended_at);

CREATE TABLE IF NOT EXISTS tg_codes (
    ticket_hash TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    purpose TEXT NOT NULL CHECK (purpose IN ('reset','login')),
    code_hash TEXT NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 0,
    used INTEGER NOT NULL DEFAULT 0,
    created_at REAL NOT NULL,
    sent_at REAL NOT NULL,
    expires_at REAL NOT NULL,
    next_url TEXT NOT NULL DEFAULT '/'
);
CREATE INDEX IF NOT EXISTS ix_tx_date ON transactions(tx_date);
CREATE INDEX IF NOT EXISTS ix_deals_stage ON deals(stage);
CREATE INDEX IF NOT EXISTS ix_appr_status ON approvals(status, approver);
-- Venture jamoasi: har venture o'z menejer(lar)i va a'zolariga ega (bo'limdan alohida)
CREATE TABLE IF NOT EXISTS venture_members (
    id INTEGER PRIMARY KEY,
    venture_id INTEGER NOT NULL REFERENCES ventures(id) ON DELETE CASCADE,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    is_manager INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    UNIQUE(venture_id, user_id)
);
CREATE INDEX IF NOT EXISTS ix_vmem_ven ON venture_members(venture_id);
-- Venture maxfiy ma'lumotlari (akkaunt/parollar): faqat asoschi va venture menejerlariga, har ko'rish audit qilinadi
CREATE TABLE IF NOT EXISTS venture_secrets (
    id INTEGER PRIMARY KEY,
    venture_id INTEGER NOT NULL REFERENCES ventures(id) ON DELETE CASCADE,
    label TEXT NOT NULL,
    username TEXT NOT NULL DEFAULT '',
    secret TEXT NOT NULL DEFAULT '',
    url TEXT NOT NULL DEFAULT '',
    note TEXT NOT NULL DEFAULT '',
    created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_vsec_ven ON venture_secrets(venture_id);
"""


# Mavjud bazalarga yangi ustunlar (CREATE TABLE IF NOT EXISTS ularni qo'shmaydi)
_NEW_COLUMNS = {
    # MOS 2.0: sessiya qaysi qurilmada ochilgani ('Men emasman' bosilsa yoki admin uzsa - o'sha qurilma sessiyalari yopiladi)
    "sessions": [("device_id", "INTEGER")],
    "calendar_events": [("audience", "TEXT NOT NULL DEFAULT 'company'"), ("recurrence", "TEXT NOT NULL DEFAULT 'none'"),
                        ("link", "TEXT NOT NULL DEFAULT ''"),
                        # Eslatma: off | 0 (shu kuni) | 1 | 7 (kun oldin), notify_time - soat
                        ("notify", "TEXT NOT NULL DEFAULT 'off'"), ("notify_time", "TEXT NOT NULL DEFAULT '09:00'"),
                        # 1 = tadbirda davomat olinadi (kim keldi / kelmadi)
                        ("track_attendance", "INTEGER NOT NULL DEFAULT 0"),
                        # Ixtiyoriy vaqt: masalan uchrashuv 14:00 dan 16:00 gacha ('' - butun kun)
                        ("start_time", "TEXT NOT NULL DEFAULT ''"), ("end_time", "TEXT NOT NULL DEFAULT ''")],
    # Xodim profili (Xodimlar bo'limi): ism-familiya alohida, kasbi, darajasi, Telegram, tug'ilgan sana, manzil, avatar (fayl tokeni)
    "users": [("first_name", "TEXT NOT NULL DEFAULT ''"), ("last_name", "TEXT NOT NULL DEFAULT ''"),
              ("profession", "TEXT NOT NULL DEFAULT ''"), ("level", "TEXT NOT NULL DEFAULT ''"),
              ("telegram", "TEXT NOT NULL DEFAULT ''"), ("birth_date", "TEXT"), ("address", "TEXT NOT NULL DEFAULT ''"),
              ("avatar", "TEXT NOT NULL DEFAULT ''"),
              # Oylik maosh: soatlik narx (hourly_cost) shundan avtomatik hisoblanadi
              ("monthly_salary", "REAL NOT NULL DEFAULT 0"),
              # Oylik qachondan hisoblanadi (YYYY-MM-DD)
              ("salary_start", "TEXT"),
              # 0 = oylik to'lanmaydi (masalan, ikkinchi shaxsiy akkaunt): xarajat hisoblanmaydi
              ("salary_paid", "INTEGER NOT NULL DEFAULT 1"),
              # v2: rank I-V (admin - NULL), maosh tuzilmasi, Falco darajasi, Telegram chat (xabarnomalar)
              ("rank", "INTEGER"), ("bonus_target", "REAL NOT NULL DEFAULT 0"), ("commission_pct", "REAL NOT NULL DEFAULT 0"),
              ("falco_level", "TEXT NOT NULL DEFAULT ''"), ("telegram_chat_id", "TEXT NOT NULL DEFAULT ''"),
              # 2.48: pasport berilgan / amal qilish sanasi va skan nusxasi (PNG/JPG/PDF; faqat maxfiy ma'lumot ko'radiganlarga)
              ("passport_issued", "TEXT"), ("passport_expires", "TEXT"), ("passport_file", "TEXT NOT NULL DEFAULT ''"),
              ("passport_file_mime", "TEXT NOT NULL DEFAULT ''"),
              # Inner Circle: maxfiy hujjat ma'lumotlari va HR yozuvlari (faqat ruxsati borlar ko'radi)
              ("passport", "TEXT NOT NULL DEFAULT ''"), ("pinfl", "TEXT NOT NULL DEFAULT ''"),
              ("hr_why", "TEXT NOT NULL DEFAULT ''"), ("hr_strengths", "TEXT NOT NULL DEFAULT ''"),
              ("hr_weaknesses", "TEXT NOT NULL DEFAULT ''"), ("hr_notes", "TEXT NOT NULL DEFAULT ''"),
              # Fozil zinapoyasi (Shogird..Fozil) va "Away" holati
              ("fozil", "INTEGER NOT NULL DEFAULT 1"), ("fozil_since", "TEXT"),
              ("away_until", "TEXT"), ("away_reason", "TEXT NOT NULL DEFAULT ''"),
              # Sig'im (bir vaqtda faol vazifalar) - Bo'sh/Band va yuklama chizig'ini shu bitta son belgilaydi;
              # qo'lda holat: '' (avto) | free | busy | away + ixtiyoriy sabab
              ("capacity", "INTEGER NOT NULL DEFAULT 5"), ("status_override", "TEXT NOT NULL DEFAULT ''"),
              ("status_note", "TEXT NOT NULL DEFAULT ''"),
              # Telegram bot: qachon ulangan (faqat bot orqali tasdiqlangan chat ishlatiladi), xabarnomalar, 2 bosqichli kirish
              ("tg_linked_at", "TEXT"), ("tg_notify", "INTEGER NOT NULL DEFAULT 1"), ("tg_2fa", "INTEGER NOT NULL DEFAULT 0"),
              # MOS 2.0 onboarding: qoidalar (sana + versiya), Telegram 2 bosqichli paroli tasdig'i, onboarding tugagan vaqt
              ("rules_accepted_at", "TEXT"), ("rules_version", "TEXT NOT NULL DEFAULT ''"), ("tg_password_confirmed_at", "TEXT"),
              ("onboarding_done_at", "TEXT")],
    # Tarjima admin tomonidan o'zgartirilganmi (1 - kod yangilanganda ham o'zgarmaydi)
    "translations": [("is_custom", "INTEGER NOT NULL DEFAULT 0")],
    # Bo'limning yopiq kanali (Telegram va h.k.) - Messenger'da "Kanalga qo'shilish"
    "departments": [("channel_url", "TEXT NOT NULL DEFAULT ''"),
                    # v2: birlik turi, yuridik shaxs, P&L yoki xarajat markazi, boshliq o'rni, yashirin (zaxira)
                    ("unit_type", "TEXT NOT NULL DEFAULT 'foundation'"), ("legal_entity", "TEXT NOT NULL DEFAULT ''"),
                    ("pnl_kind", "TEXT NOT NULL DEFAULT 'cost'"), ("head_seat_id", "INTEGER"), ("is_hidden", "INTEGER NOT NULL DEFAULT 0"),
                    # Ish tabi: bo'limning nomlangan tekshiruvchisi (maqsad - 48 soatda javob)
                    ("reviewer_id", "INTEGER")],
    # v2: venture portfeli
    "ventures": [("venture_class", "TEXT NOT NULL DEFAULT 'showcase'"), ("lead_user_id", "INTEGER"),
                 ("m_share_pct", "REAL NOT NULL DEFAULT 0"), ("last_review", "TEXT"),
                 # Yuklangan logo (diskda, token) + havolalar (Instagram, Telegram, kanal, sayt)
                 ("logo_file", "TEXT"), ("logo_file_mime", "TEXT"),
                 ("instagram", "TEXT NOT NULL DEFAULT ''"), ("telegram", "TEXT NOT NULL DEFAULT ''"),
                 ("channel", "TEXT NOT NULL DEFAULT ''"), ("website", "TEXT NOT NULL DEFAULT ''")],
    # v2: ariza turi (pul so'rovi -> tasdiq), summa
    "requests": [("kind", "TEXT NOT NULL DEFAULT 'work'"), ("amount", "REAL NOT NULL DEFAULT 0"), ("approval_id", "INTEGER"),
                 # 2.14: rad etish turi, javob muddati o'tib COO'ga yuborilgan vaqt, Asoschi/COO nusxasi
                 ("reject_type", "TEXT NOT NULL DEFAULT ''"), ("escalated_at", "TEXT"),
                 ("cc_founder", "INTEGER NOT NULL DEFAULT 0"), ("cc_coo", "INTEGER NOT NULL DEFAULT 0"),
                 # 2.45 Messenger v2: 4 bosqich, kim kutilyapti, natija, taymerlar
                 ("done_when", "TEXT NOT NULL DEFAULT ''"), ("due_at", "TEXT"), ("urgent", "INTEGER NOT NULL DEFAULT 0"),
                 ("urgent_reason", "TEXT NOT NULL DEFAULT ''"), ("waiting_on_user_id", "INTEGER"), ("close_reason", "TEXT NOT NULL DEFAULT ''"),
                 ("result_note", "TEXT NOT NULL DEFAULT ''"), ("escalation_level", "INTEGER NOT NULL DEFAULT 0"),
                 ("auto_closed", "INTEGER NOT NULL DEFAULT 0"), ("accepted_at", "TEXT"), ("done_at", "TEXT"),
                 ("stage_changed_at", "TEXT"), ("send_backs", "INTEGER NOT NULL DEFAULT 0"), ("follow_up_of", "INTEGER")],
    # v2: ro'yxatdan o'tishda IP shartnomasiga rozilik
    "signups": [("ip_consent", "INTEGER NOT NULL DEFAULT 0")],
    # Karta doskada: qaysi doska, qaysi ustun, ustun ichidagi tartib
    # Ustun (prototipdagi "Add Column" oynasi): tavsif, muddat, eslatma, mas'ul
    "board_columns": [("description", "TEXT NOT NULL DEFAULT ''"), ("deadline", "TEXT"), ("notify", "INTEGER NOT NULL DEFAULT 1"),
                      ("assignee_id", "INTEGER REFERENCES users(id) ON DELETE SET NULL")],
    "tasks": [("size", "TEXT NOT NULL DEFAULT ''"),   # hajm: S=1, M=2, L=4 ball - vazifa beruvchi qo'yadi
              # Arxiv: vazifa o'chirilmaydi, ro'yxat va doskalardan yashiriladi; "Arxiv" tabida qaytarish yoki o'chirish mumkin
              ("archived_at", "TEXT"), ("archived_by", "INTEGER"), ("archived_from", "TEXT NOT NULL DEFAULT ''"),
              ("seat_id", "INTEGER REFERENCES seats(id) ON DELETE SET NULL"), ("board_id", "INTEGER REFERENCES boards(id) ON DELETE SET NULL"),
              ("column_id", "INTEGER REFERENCES board_columns(id) ON DELETE SET NULL"),
              ("position", "INTEGER NOT NULL DEFAULT 0"),
              # Muddatdan oldin eslatma: off | 0 | 1 | 3 (kun oldin)
              ("notify", "TEXT NOT NULL DEFAULT 'off'"),
              # Tasks 2.14: tekshiruvchi (ariza beruvchi yoki vazifa bergan), qabul/bajarish vaqtlari, sarflangan soat
              ("reviewer_id", "INTEGER REFERENCES users(id) ON DELETE SET NULL"), ("accepted_at", "TEXT"),
              ("completed_at", "TEXT"), ("approved_at", "TEXT"), ("spent_hours", "REAL NOT NULL DEFAULT 0"),
              # 2.18: maqsad (bottleneck / mijoz; o'rin=seat_id, venture=venture_id), "bajarildi degani", blok, eskalatsiya
              ("bottleneck_id", "INTEGER"), ("client_id", "INTEGER"), ("done_means", "TEXT NOT NULL DEFAULT ''"),
              ("blocked_at", "TEXT"), ("blocked_reason", "TEXT NOT NULL DEFAULT ''"), ("blocked_by_text", "TEXT NOT NULL DEFAULT ''"),
              ("blocked_user_id", "INTEGER"), ("escalation", "INTEGER NOT NULL DEFAULT 0"),
              # Ko'rinish: team (bo'lim ko'radi) | private (faqat men - shaxsiy vazifa)
              ("visibility", "TEXT NOT NULL DEFAULT 'team'")],
    # Loyiha egasi (asoschi yaratsa - o'zi; boshqalarga majburiy)
    "boards": [("owner_id", "INTEGER REFERENCES users(id) ON DELETE SET NULL"),
               # 2.18: maqsad va soat byudjeti
               ("seat_id", "INTEGER"), ("bottleneck_id", "INTEGER"), ("client_id", "INTEGER"), ("venture_id", "INTEGER"),
               ("hours_budget", "REAL NOT NULL DEFAULT 0")],
}


def init():
    conn = get()
    conn.executescript(SCHEMA)
    conn.executescript(SCHEMA_V2)
    for tbl, cols in _NEW_COLUMNS.items():
        have = {r["name"] for r in conn.execute(f"PRAGMA table_info({tbl})")}
        for name, ddl in cols:
            if name not in have:
                conn.execute(f"ALTER TABLE {tbl} ADD COLUMN {name} {ddl}")
                if (tbl, name) == ("users", "monthly_salary"):
                    # Eski bazalar: oylik = soatlik narx x oydagi ish soatlari
                    conn.execute("UPDATE users SET monthly_salary=ROUND(hourly_cost * ?)", (MONTH_HOURS_DEFAULT,))
                if (tbl, name) == ("translations", "is_custom"):
                    # Avval admin tahrirlagan matnlar (audit jurnalidan) saqlanib qoladi
                    conn.execute("""UPDATE translations SET is_custom=1 WHERE key IN (
                                    SELECT json_extract(after_json, '$.key') FROM audit_log WHERE entity='Translation')""")
    # Eski bazada attachments.entity cheklovida 'column' yo'q - jadval qayta quriladi (ma'lumot saqlanadi)
    sql = conn.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='attachments'").fetchone()
    if sql and "'column'" not in sql[0]:
        new_sql = sql[0].replace("'event'))", "'event','column'))", 1).replace("CREATE TABLE attachments", "CREATE TABLE attachments_v2", 1)
        if "attachments_v2" in new_sql and "'column'" in new_sql:
            conn.commit()
            conn.execute("PRAGMA foreign_keys=OFF")
            conn.execute(new_sql)
            conn.execute("INSERT INTO attachments_v2 SELECT * FROM attachments")
            conn.execute("DROP TABLE attachments")
            conn.execute("ALTER TABLE attachments_v2 RENAME TO attachments")
            conn.execute("CREATE INDEX IF NOT EXISTS ix_attach_ent ON attachments(entity, entity_id)")
            conn.commit()
            conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("CREATE INDEX IF NOT EXISTS ix_tasks_board ON tasks(board_id, column_id, position)")
    # Qo'lda yozilgan (bot orqali tasdiqlanmagan) chat ID lar ishlatilmaydi: xato raqam bo'lsa ma'lumot begona odamga ketardi
    conn.execute("UPDATE users SET telegram_chat_id='', tg_2fa=0 WHERE tg_linked_at IS NULL AND (telegram_chat_id != '' OR tg_2fa != 0)")
    # Bitta Telegram chat - faqat bitta xodim
    conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS ux_users_tgchat ON users(telegram_chat_id) WHERE telegram_chat_id != ''")
    # Eski belgilar: bo'limi bor bo'lsa - o'sha bo'lim uchun (chosen)
    conn.execute("UPDATE calendar_events SET audience='chosen' WHERE department_id IS NOT NULL AND audience='company'")
    conn.commit()


def q(sql, args=()):
    return get().execute(sql, args).fetchall()


def q1(sql, args=()):
    return get().execute(sql, args).fetchone()


def ex(sql, args=()):
    conn = get()
    try:
        cur = conn.execute(sql, args)
        conn.commit()
    except Exception:
        # Xato bo'lsa ochiq tranzaksiya yopiladi - aks holda baza boshqa oqimlar uchun qulflanib qoladi ("database is locked")
        conn.rollback()
        raise
    return cur.lastrowid


def row_dict(row):
    return dict(row) if row is not None else None


def audit(actor_id, entity, entity_id, before=None, after=None):
    """AuditLog: kim, nimani, qachon o'zgartirdi (oldin/keyin JSON)."""
    def clean(d):
        if d is None:
            return None
        d = dict(d)
        d.pop("password_hash", None)
        return json.dumps(d, ensure_ascii=False, default=str)

    ex(
        "INSERT INTO audit_log(actor_id, entity, entity_id, before_json, after_json, created_at) VALUES (?,?,?,?,?,?)",
        (actor_id, entity, entity_id, clean(before), clean(after), now()),
    )


# Ish vaqti yozuvi (timelogs, alias "l") xarajati: xodimning oyligi hisoblana boshlagan kundan oldin - 0
# va oylik to'lanmaydigan akkauntlar uchun ham - 0
LOG_COST = ("(CASE WHEN EXISTS (SELECT 1 FROM users su WHERE su.id=l.user_id AND su.salary_paid=1 "
            "AND l.work_date >= COALESCE(su.salary_start, '')) THEN l.cost ELSE 0 END)")

MONTH_HOURS_DEFAULT = 176  # 22 ish kuni x 8 soat


def month_hours():
    """Bir oydagi ish soatlari (sozlama: month_hours). Soatlik narx = oylik maosh / shu son."""
    try:
        h = int(setting("month_hours", str(MONTH_HOURS_DEFAULT)))
    except ValueError:
        h = MONTH_HOURS_DEFAULT
    return h if 1 <= h <= 744 else MONTH_HOURS_DEFAULT


def hourly_from_monthly(monthly):
    return round(max(0.0, monthly) / month_hours(), 2)


def setting(key, default=""):
    forced = config.setting_override(key)
    if forced is not None:
        return forced
    r = q1("SELECT value FROM settings WHERE key=?", (key,))
    return r["value"] if r else default


def notify(user_id, text, link="", tg_text=None):
    """Saytdagi bildirishnoma + (xodim Telegram'ni ulagan va xabarnomalarni yoqqan bo'lsa) Telegram xabari.
    tg_text - Telegram uchun batafsilroq matn (bo'lmasa text ishlatiladi)."""
    nid = ex(
        "INSERT INTO notifications(user_id, text, link, created_at) VALUES (?,?,?,?)",
        (user_id, text, link, now()),
    )
    try:
        from . import telegram
        telegram.notify_user(user_id, tg_text or text, nid)
    except Exception:  # noqa: BLE001 - Telegram ixtiyoriy, bildirishnoma baribir saqlangan
        pass
    return nid
