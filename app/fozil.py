"""Fozil zinapoyasi (M Culture): Shogird -> Hunarmand -> Usta -> Ustoz -> Fozil.

Rank ish bilan topiladi: uni faqat People team (M Culture) o'zgartiradi - sabab va kamida bitta
tasdiqlangan vazifa (dalil) bilan. Ustoz va Fozilga ko'tarishni asoschi tasdiqlaydi, lekin rankni
o'zi to'g'ridan-to'g'ri qo'ymaydi. Har bir o'zgarish rank_history'da saqlanadi.
"""
from . import db, perms

NAMES = {1: "Shogird", 2: "Hunarmand", 3: "Usta", 4: "Ustoz", 5: "Fozil"}
NEEDS_FOUNDER = (4, 5)          # Ustoz va Fozil - asoschi tasdig'i bilan

# Spetsifikatsiya: viewBox 0 0 240 240, ustunlar 32 keng, oralig'i 8, tepasi 45° kesilgan (M'ning V'si)
BARS = ("24,32 56,64 56,208 24,208", "64,72 96,104 96,208 64,208", "104,112 120,128 136,112 136,208 104,208",
        "144,104 176,72 176,208 144,208", "184,64 216,32 216,208 184,208")
EARNED, GOLD = "#0E7C7B", "#D6B25E"


def icon(level, size=24, cls=""):
    """Besh ustun chapdan o'ngga to'ladi: topilgan - firuza, topilmagan - kulrang. Fozil - butunlay oltin."""
    level = max(1, min(5, int(level or 1)))
    polys = []
    for i, pts in enumerate(BARS, start=1):
        fill = GOLD if level == 5 else (EARNED if i <= level else "var(--fz-empty)")
        polys.append(f'<polygon points="{pts}" fill="{fill}"/>')
    return (f'<svg class="fz {cls}" width="{size}" height="{size}" viewBox="0 0 240 240" role="img" '
            f'aria-label="{NAMES[level]}">{"".join(polys)}</svg>')


def level_of(u):
    return max(1, min(5, int(u["fozil"] or 1))) if u is not None and "fozil" in u.keys() else 1


def people_team_exists():
    return bool(db.q1("""SELECT 1 FROM memberships m JOIN departments d ON d.id=m.department_id JOIN users u ON u.id=m.user_id
                         WHERE d.code IN ('culture','hr') AND u.is_active=1 LIMIT 1"""))


def can_change(u, target):
    """Rankni o'zgartirish (taklif qilish): M Culture. People team hali yo'q bo'lsa - asoschi/CEO."""
    if u is None or target is None or u["id"] == target["id"]:
        return False
    return perms.in_culture(u) or (perms.is_ceo(u) and not people_team_exists())


def can_approve(u):
    """Ustoz/Fozil tasdig'i: asoschi (asoschi belgilanmagan bo'lsa - tizim egasi)."""
    if u is None:
        return False
    return perms.is_founder(u) or (perms.is_ceo(u) and not perms.founder_id())


def pending(user_id):
    return db.q1("SELECT * FROM rank_history WHERE user_id=? AND status='pending' ORDER BY id DESC LIMIT 1", (user_id,))


def history(user_id):
    return db.q("""SELECT h.*, p.full_name pname, d.full_name dname FROM rank_history h
                   LEFT JOIN users p ON p.id=h.proposed_by LEFT JOIN users d ON d.id=h.decided_by
                   WHERE h.user_id=? ORDER BY h.id DESC""", (user_id,))


def propose(u, target, to_rank, reason, evidence_ids):
    """Rank o'zgarishi. Ustoz/Fozil -> 'pending' (asoschi tasdiqlaydi), qolganlari darhol kuchga kiradi."""
    now = db.now()
    frm = level_of(target)
    status = "pending" if to_rank in NEEDS_FOUNDER and to_rank > frm else "approved"
    hid = db.ex("""INSERT INTO rank_history(user_id, from_rank, to_rank, reason, evidence, status, proposed_by, decided_by, decided_at, created_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?)""",
                (target["id"], frm, to_rank, reason, ",".join(str(i) for i in evidence_ids), status, u["id"],
                 u["id"] if status == "approved" else None, now if status == "approved" else None, now))
    if status == "approved":
        db.ex("UPDATE users SET fozil=?, fozil_since=? WHERE id=?", (to_rank, db.today(), target["id"]))
    db.audit(u["id"], "User", target["id"], {"fozil": frm}, {"fozil": to_rank, "status": status, "reason": reason})
    return hid, status


def decide(u, hid, approve):
    h = db.q1("SELECT * FROM rank_history WHERE id=? AND status='pending'", (hid,))
    if not h:
        return None
    now = db.now()
    db.ex("UPDATE rank_history SET status=?, decided_by=?, decided_at=? WHERE id=?",
          ("approved" if approve else "rejected", u["id"], now, hid))
    if approve:
        db.ex("UPDATE users SET fozil=?, fozil_since=? WHERE id=?", (h["to_rank"], db.today(), h["user_id"]))
    db.audit(u["id"], "User", h["user_id"], None, {"fozil_decision": "approved" if approve else "rejected", "to": h["to_rank"]})
    return h
