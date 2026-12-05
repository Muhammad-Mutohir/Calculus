"""Eslatmalar: kalendar belgisi va karta muddatidan oldin bildirishnoma (qo'ng'iroqcha) yuboriladi.

run.py serverni ishga tushirganda har daqiqada run_due() chaqiriladi (alohida oqimda).
Xohlasangiz cron orqali ham: `python3 run.py remind`.
Har bir eslatma bir marta ketadi (reminders_sent jadvali). Server o'chiq turgan bo'lsa, 24 soatdan eski
eslatmalar endi yuborilmaydi - kechikkan "eslatma" foydasiz.
"""
import sqlite3
from datetime import date, datetime, time, timedelta

from . import db, perms
from .i18n import t
from .views_calendar import occurrences

WINDOW = timedelta(hours=24)


def _lang(user_id):
    r = db.q1("SELECT lang FROM users WHERE id=?", (user_id,))
    return (r["lang"] if r else None) or "uz"


def _claim(key):
    """Eslatmani "yuborildi" deb belgilaydi. Avval yuborilgan bo'lsa - False."""
    # INSERT OR IGNORE: takroriy kalitda xato chiqmaydi va tranzaksiya ochiq qolmaydi (avval bazani qulflab qo'yardi)
    conn = db.get()
    try:
        cur = conn.execute("INSERT OR IGNORE INTO reminders_sent(key, created_at) VALUES (?,?)", (key, db.now()))
        conn.commit()
    except sqlite3.Error:
        conn.rollback()
        raise
    return cur.rowcount == 1


def _hm(v, default="09:00"):
    try:
        h, m = (v or default).split(":")
        return time(int(h), int(m))
    except (ValueError, TypeError):
        h, m = default.split(":")
        return time(int(h), int(m))


def _due(at, now):
    return now - WINDOW < at <= now


def run_due(now=None):
    """Vaqti kelgan eslatmalarni yuboradi. Yuborilgan bildirishnomalar sonini qaytaradi."""
    now = now or db.local_now()
    today = now.date()
    start, end = (today - timedelta(days=1)).isoformat(), (today + timedelta(days=8)).isoformat()
    sent = 0

    # Kalendar belgilari (takrorlanadiganlari ham)
    users = None
    for e in db.q("""SELECT * FROM calendar_events WHERE notify != 'off' AND event_date <= ?
                     AND (recurrence != 'none' OR event_date >= ?)""", (end, start)):
        days = int(e["notify"]) if e["notify"].isdigit() else 0
        for occ in occurrences(e, start, end):
            at = datetime.combine(date.fromisoformat(occ) - timedelta(days=days), _hm(e["notify_time"]))
            if not _due(at, now) or not _claim(f"ev:{e['id']}:{occ}"):
                continue
            if e["audience"] == "private":
                targets = [e["creator_id"]]
            else:
                if users is None:
                    users = db.q("SELECT * FROM users WHERE is_active=1")
                targets = [x["id"] for x in users if perms.event_reaches(x, e)]
            for uid in targets:
                if uid:
                    db.notify(uid, t(_lang(uid), "notif.cal_remind", title=e["title"], date=occ, time=e["notify_time"]),
                              f"/calendar/{e['id']}")
                    sent += 1

    # Kartalar: muddatdan N kun oldin, soat - "reminder_time" sozlamasi
    rt = _hm(db.setting("reminder_time", "09:00"))
    for x in db.q("""SELECT * FROM tasks WHERE notify != 'off' AND due_date IS NOT NULL AND status != 'done' AND archived_at IS NULL
                     AND due_date BETWEEN ? AND ?""", (start, end)):
        days = int(x["notify"]) if x["notify"].isdigit() else 0
        at = datetime.combine(date.fromisoformat(x["due_date"]) - timedelta(days=days), rt)
        if not _due(at, now) or not _claim(f"task:{x['id']}:{x['due_date']}:{x['notify']}"):
            continue
        uid = x["assignee_id"] or x["creator_id"]
        if uid:
            db.notify(uid, t(_lang(uid), "notif.task_remind", title=x["title"], date=x["due_date"]), f"/tasks/{x['id']}")
            sent += 1
    return sent


def run_v2(now=None):
    """v2 eslatmalari (bildirishnoma; db.notify uni Telegram'ga ham yuboradi): topshirilmagan kunlik/haftalik hisobotlar va dushanba kungi haftalik dayjest.
    Har bir xabar bir marta yuboriladi (tg_sent kaliti). Ish vaqti boshlanganidan keyin ishlaydi."""
    from . import money as M, telegram
    from .views_money import missing_reports
    now = now or db.local_now()
    if now.strftime("%H:%M") < (db.setting("reminder_time", "09:00") or "09:00"):
        return 0
    sent = 0
    for kind, uid, _name, period in missing_reports():
        key = f"rep:{kind}:{uid}:{period}"
        if db.q1("SELECT 1 FROM tg_sent WHERE key=?", (key,)):
            continue
        text = f"Hisobot topshirilmagan: {'kunlik' if kind == 'daily' else 'haftalik'} ({period})"
        db.notify(uid, text, "/council/reports?kind=" + kind)
        db.ex("INSERT OR IGNORE INTO tg_sent(key, sent_at) VALUES (?,?)", (key, db.now()))
        sent += 1
    # Ustun muddati: eslatma yoqilgan bo'lsa, mas'ulga bir kun oldin va shu kuni
    today = now.date().isoformat()
    tomorrow = (now.date() + timedelta(days=1)).isoformat()
    for c in db.q("""SELECT c.*, b.name bname FROM board_columns c JOIN boards b ON b.id=c.board_id
                     WHERE c.notify=1 AND c.assignee_id IS NOT NULL AND c.deadline IN (?,?)""", (today, tomorrow)):
        key = f"col:{c['id']}:{c['deadline']}:{'0' if c['deadline'] == today else '1'}"
        if db.q1("SELECT 1 FROM tg_sent WHERE key=?", (key,)):
            continue
        text = f"Ustun muddati {'bugun' if c['deadline'] == today else 'ertaga'}: {c['title']} ({c['bname']})"
        db.notify(c["assignee_id"], text, f"/boards/{c['board_id']}")
        db.ex("INSERT OR IGNORE INTO tg_sent(key, sent_at) VALUES (?,?)", (key, db.now()))
        sent += 1
    if now.weekday() == 0:  # dushanba: haftalik dayjest Kengashga
        week = now.strftime("%G-W%V")
        month = M.month_of()
        rev, target = M.revenue(month), M.target_sum()
        pend = db.q1("SELECT COUNT(*) c FROM approvals WHERE status='pending'")["c"]
        digest = (f"MOS haftalik dayjest\nOy daromadi: {rev:,.0f} so'm ({round(rev / target * 100) if target else 0}% maqsad)\n"
                  f"Faol retainerlar: {db.q1('SELECT COUNT(*) c FROM retainers WHERE status=?', ('active',))['c']}, MRR {M.mrr():,.0f}\n"
                  f"Kutilayotgan tasdiqlar: {pend}").replace(",", " ")
        for r in db.q("SELECT id FROM users WHERE is_active=1 AND rank IN (1,2)"):
            if telegram.send_once(f"digest:{week}:{r['id']}", r["id"], digest):
                sent += 1
    return sent


def run_request_sla(now=None):
    """2.45 Messenger v2: so'rov taymerlari - eslatma, eskalatsiya (boshliq -> COO), 72 soatda avtomatik yopish."""
    from . import rq2
    return rq2.run_timers(now)


ESCALATE_DAYS = ((1, 1), (2, 2), (4, 3))       # (muddatdan necha kun o'tdi, daraja): 1 ijrochi, 2 bo'lim boshlig'i, 3 COO
BLOCKED_HOURS = 48


def run_escalation(now=None):
    """Muddati o'tgan vazifa o'zi zinapoyadan ko'tariladi: ijrochi -> bo'lim boshlig'i -> COO. Har daraja bir marta."""
    from datetime import date
    from .views_work import _coo_ids
    today = (now or db.local_now()).date()
    sent = 0
    rows = db.q("""SELECT * FROM tasks WHERE archived_at IS NULL AND status!='done' AND due_date IS NOT NULL AND due_date!=''
                   AND due_date < ? AND escalation < 3""", (today.isoformat(),))
    for x in rows:
        try:
            late = (today - date.fromisoformat(x["due_date"][:10])).days
        except ValueError:
            continue
        level = max([lv for d, lv in ESCALATE_DAYS if late >= d] or [0])
        if level <= x["escalation"]:
            continue
        for lv in range(x["escalation"] + 1, level + 1):
            if lv == 1:
                who = {x["assignee_id"]} - {None}
            elif lv == 2:
                who = {r["user_id"] for r in db.q("SELECT user_id FROM memberships WHERE department_id=? AND is_head=1",
                                                  (x["department_id"],))} | ({x["creator_id"]} - {None})
            else:
                who = set(_coo_ids())
            for uid in who:
                db.notify(uid, t(_lang(uid), f"esc.l{lv}", title=x["title"], days=late), f"/tasks/{x['id']}")
                sent += 1
        db.ex("UPDATE tasks SET escalation=? WHERE id=?", (level, x["id"]))
    return sent


def run_blocked_report(now=None):
    """Kuniga bir marta (09:00 dan keyin): 48 soatdan ortiq bloklangan vazifalar - COO'ga."""
    from datetime import timedelta
    from .views_work import _coo_ids
    now = now or db.local_now()
    if now.hour < 9:
        return 0
    key = "blocked_report:" + now.date().isoformat()
    if db.q1("SELECT 1 FROM job_runs WHERE key=?", (key,)):
        return 0
    limit = (now - timedelta(hours=BLOCKED_HOURS)).strftime("%Y-%m-%d %H:%M:%S")
    rows = db.q("""SELECT t.*, d.name dname FROM tasks t JOIN departments d ON d.id=t.department_id
                   WHERE t.archived_at IS NULL AND t.status!='done' AND t.blocked_at IS NOT NULL AND t.blocked_at <= ?
                   ORDER BY t.blocked_at""", (limit,))
    db.ex("INSERT OR REPLACE INTO job_runs(key, ran_at) VALUES (?,?)", (key, db.now()))
    if not rows:
        return 0
    for uid in _coo_ids():
        lines = "\n".join(f"• {r['title']} ({r['dname']}) — {r['blocked_reason'][:80]}" for r in rows[:10])
        more = f"\n+{len(rows) - 10}" if len(rows) > 10 else ""
        db.notify(uid, t(_lang(uid), "block.report", n=len(rows)) + "\n" + lines + more, "/tasks/all?blocked=1")
    return len(rows)
