"""Vazifa holatlari mashinasi (Tasks 2.14): kim kartani qaysi holatga o'tkaza oladi va nima talab qilinadi.

  Ijrochi (faqat O'Z kartasi): Tayinlandi -> Qabul qildim -> Qilyapman -> Bajardim / Tekshiruvga
      * "Qilyapman" - bir vaqtda ko'pi bilan 3 ta karta
      * "Bajardim"/"Tekshiruvga" - sarflangan soat majburiy (xarajat va ishonchlilik uchun)
  Tekshiruvchi (vazifani bergan, ariza beruvchi yoki ijrochidan yuqoridagi rahbar):
      * Tasdiqlandi - faqat u
      * Tuzatishga qaytarish - nima tuzatilishi kerakligi (izoh) majburiy
      * Tashlash - sabab majburiy
  Vaqt avtomatik: qabul qilingan payt (accepted_at) -> bajarilgan payt (completed_at) -> tasdiqlangan (approved_at).

Doskasiz vazifalar (todo / in_progress / review / done) shu qoidalarga holat orqali bo'ysunadi.
"""
from datetime import datetime

from . import db, perms
from .i18n import t

WORK_TYPES = ("assigned", "acknowledged", "in_progress", "return_fixes")
DONE_TYPES = ("completed", "in_review")
NEED_REASON = ("return_fixes", "dropped")
STARTED_TYPES = ("acknowledged", "in_progress", "completed", "in_review", "approved")
IN_PROGRESS_LIMIT = 3
STATUS_TYPE = {"todo": "assigned", "in_progress": "in_progress", "review": "in_review", "done": "approved"}
MIN_REASON = 5


class StepError(Exception):
    """key - matn kaliti (sahifaga ?err=key), need: 'hours' | 'reason' | '' (taqiq)."""

    def __init__(self, req, key, need="", status=409):
        super().__init__(key)
        self.key, self.need, self.status = key, need, status
        self.msg = t(req, key)


def current_type(x):
    if x["column_id"]:
        c = db.q1("SELECT type FROM board_columns WHERE id=?", (x["column_id"],))
        if c:
            return c["type"]
    return STATUS_TYPE.get(x["status"], "assigned")


def _in_progress_count(user_id, except_id):
    return db.q1("""SELECT COUNT(*) n FROM tasks WHERE assignee_id=? AND id!=? AND status='in_progress'
                    AND archived_at IS NULL AND (column_id IS NULL OR column_id IN
                    (SELECT id FROM board_columns WHERE type='in_progress'))""", (user_id, except_id))["n"]


def check(req, u, x, typ, hours=None, reason=""):
    """Tekshiradi; mumkin bo'lmasa StepError. hours: float yoki None, reason: str."""
    cur = current_type(x)
    if typ == cur:
        return
    if not perms.can_move_task_to(u, x, typ):
        if x["assignee_id"] == u["id"]:
            raise StepError(req, "flow.err_review_only", status=403)
        raise StepError(req, "flow.err_not_yours", status=403)
    if typ == "dropped" and not perms.can_drop_task(u, x):
        raise StepError(req, "flow.err_drop_head", status=403)
    if typ in NEED_REASON and len((reason or "").strip()) < MIN_REASON:
        raise StepError(req, "flow.need_reason_" + typ, need="reason")
    if cur in DONE_TYPES + ("approved",) and typ in WORK_TYPES and len((reason or "").strip()) < MIN_REASON:
        raise StepError(req, "flow.need_reason_return_fixes", need="reason")      # tekshiruvdan qaytarish - nima tuzatish
    if typ in DONE_TYPES and cur in WORK_TYPES and x["assignee_id"] == u["id"]:
        if hours is None or not (0 < hours <= 200):
            raise StepError(req, "flow.need_hours", need="hours")
    if typ == "in_progress" and x["assignee_id"] and cur != "in_progress" and \
            _in_progress_count(x["assignee_id"], x["id"]) >= IN_PROGRESS_LIMIT:
        raise StepError(req, "flow.err_limit")


def apply(u, x, typ, hours=None, reason=""):
    """Vaqt belgilari, sarflangan soat (timelogs) va tarix yozuvlari. Holat/ustun chaqiruvchida yangilanadi."""
    cur = current_type(x)
    if typ == cur:
        return
    now = db.now()
    sets = {}
    if typ in STARTED_TYPES and not x["accepted_at"]:
        sets["accepted_at"] = now
    if typ in DONE_TYPES and cur in WORK_TYPES:
        sets["completed_at"] = now
    if typ == "approved":
        sets["approved_at"] = now
        if not x["completed_at"]:
            sets["completed_at"] = now
    if typ in WORK_TYPES and cur in DONE_TYPES + ("approved",):
        sets["approved_at"] = None                   # qaytarildi - qayta topshiriladi
    if hours and typ in DONE_TYPES and cur in WORK_TYPES:
        sets["spent_hours"] = round((x["spent_hours"] or 0) + hours, 2)
        worker = db.q1("SELECT * FROM users WHERE id=?", (x["assignee_id"] or u["id"],))
        cost = round(hours * (worker["hourly_cost"] or 0), 2) if worker else 0
        db.ex("""INSERT INTO timelogs(user_id, department_id, venture_id, task_id, work_date, hours, note, cost, created_at)
                 VALUES (?,?,?,?,?,?,?,?,?)""", (worker["id"] if worker else u["id"], x["department_id"], x["venture_id"], x["id"],
                                                 db.today(), hours, "Topshirildi", cost, now))
        note("submitted", x["id"], u["id"], f"{hours:g}")
    if typ in NEED_REASON:
        note(typ, x["id"], u["id"], (reason or "").strip()[:1000])
    elif cur in DONE_TYPES + ("approved",) and typ in WORK_TYPES:
        note("return_fixes", x["id"], u["id"], (reason or "").strip()[:1000])
    elif typ == "approved":
        note("approved", x["id"], u["id"], "")
    elif typ in ("acknowledged", "in_progress") and cur == "assigned":
        note("accepted", x["id"], u["id"], "")
    if sets:
        db.ex("UPDATE tasks SET " + ", ".join(f"{k}=?" for k in sets) + " WHERE id=?", (*sets.values(), x["id"]))
    if typ == "approved" and x["request_id"]:
        # Ariza beruvchi (tekshiruvchi) tasdiqladi - ariza ham yopiladi
        r = db.q1("SELECT * FROM requests WHERE id=?", (x["request_id"],))
        if r and r["status"] in ("accepted", "in_progress", "done"):
            from . import rq2
            db.ex("UPDATE requests SET status='closed', closed_at=?, stage_changed_at=?, updated_at=? WHERE id=?", (now, now, now, r["id"]))
            rq2.recompute(r["id"])
            rq2.event(r["id"], u["id"], "confirmed", rq2.STAGE[r["status"]], "closed", note="task")
            db.audit(u["id"], "Request", r["id"], {"status": r["status"]}, {"status": "closed"})


def note(kind, task_id, author_id, body=""):
    db.ex("INSERT INTO task_notes(task_id, author_id, kind, body, created_at) VALUES (?,?,?,?,?)",
          (task_id, author_id, kind, body, db.now()))


def duration(x):
    """Qabul qilingandan bajarilgangacha (yoki hozirgacha) - daqiqalar. Qabul qilinmagan bo'lsa None."""
    if not x["accepted_at"]:
        return None, False
    try:
        a = datetime.fromisoformat(x["accepted_at"][:19])
        end = x["completed_at"]
        b = datetime.fromisoformat((end or db.now())[:19])
    except ValueError:
        return None, False
    return max(0, int((b - a).total_seconds() // 60)), bool(end)


def fmt_duration(req, minutes):
    if minutes is None:
        return "—"
    d, rest = divmod(minutes, 1440)
    h, m = divmod(rest, 60)
    if d:
        return t(req, "flow.dur_dh", d=d, h=h)
    if h:
        return t(req, "flow.dur_hm", h=h, m=m)
    return t(req, "flow.dur_m", m=m)


def step_inputs(req):
    """Formadan soat va sabab."""
    raw = (req.f("hours") or "").replace(",", ".")
    try:
        hours = float(raw) if raw else None
    except ValueError:
        hours = None
    if hours is not None and hours != hours:      # NaN
        hours = None
    return hours, req.f("reason")[:1000]


def error_response(e):
    import json
    from .web import Response
    return Response(json.dumps({"error": e.msg, "need": e.need}), e.status, "application/json; charset=utf-8")


RELIABILITY_DAYS = 90


def reliability(user_id):
    """Ishonchlilik: oxirgi 90 kunda bajarilgan (muddatli) vazifalarning necha foizi o'z vaqtida topshirilgan.
    Qaytaradi: (ball yoki None, jami, vaqtida, qaytarilgan soni)."""
    from datetime import date, timedelta
    since = (date.fromisoformat(db.today()) - timedelta(days=RELIABILITY_DAYS)).isoformat()
    rows = db.q("""SELECT id, due_date, completed_at FROM tasks WHERE assignee_id=? AND status='done' AND completed_at IS NOT NULL
                   AND substr(completed_at,1,10) >= ? AND due_date IS NOT NULL AND due_date!=''""", (user_id, since))
    if not rows:
        return None, 0, 0, 0
    on_time = sum(1 for r in rows if r["completed_at"][:10] <= r["due_date"][:10])
    ids = ",".join(str(r["id"]) for r in rows)
    returned = db.q1(f"SELECT COUNT(*) n FROM task_notes WHERE kind='return_fixes' AND task_id IN ({ids})")["n"]
    return round(on_time * 100 / len(rows)), len(rows), on_time, returned


def reliability_html(req, user_id):
    score, total, on_time, returned = reliability(user_id)
    if score is None:
        return f'<span class="muted">{t(req, "rel.none")}</span>'
    cls = "ok" if score >= 85 else ("warn" if score >= 60 else "bad")
    return (f'<b class="rel rel-{cls}">{score}%</b> <span class="muted">{t(req, "rel.detail", on=on_time, n=total, r=returned)}</span>')
