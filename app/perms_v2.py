"""v2 ruxsatlari: RANK (I-V) bo'yicha. Daromad modullari (savdo, retainer, pul, tasdiq, Kengash paneli,
tashkiliy tuzilma) shu yerda. Eski modullar (kalendar, messenger, vazifalar) perms.py dagi rol qoidalarida qoladi:
rank saqlanganda rol avtomatik belgilanadi (RANK_ROLE).

Ranklar:
  I   Asoschi       - hammasi; chegaradan yuqorini tasdiqlaydi; narxlar, o'rinlar, venture sinfi
  II  Kengash       - COO va bo'lim boshliqlari: o'z birligi + kompaniya paneli; COO chegaradan pastni tasdiqlaydi
  III Lead          - jamoa rahbari: o'z jamoasi (birligi)
  IV  Mutaxassis    - o'z ishlari, o'z lidlari va bitimlari
  V   Hissa qo'shuvchi - faqat biriktirilgan loyiha
Admin - rank emas, texnik rol: hamma sozlamani ko'radi, lekin pul va boshqaruv qarorlarini tasdiqlamaydi.
"""
from . import db

RANKS = (1, 2, 3, 4, 5)
RANK_ROLE = {1: "executive", 2: "head", 3: "member", 4: "member", 5: "member"}
ROLE_RANK = {"executive": 1, "head": 2, "member": 4}


def rank(u):
    """Foydalanuvchi ranki (1-5). Asoschi doim 1 (texnik roli admin bo'lsa ham). Boshqa admin - None."""
    if u is None:
        return None
    if is_founder(u):
        return 1
    if u["role"] == "admin":
        return None
    r = u["rank"] if "rank" in u.keys() else None
    return r or ROLE_RANK.get(u["role"], 4)


def is_admin(u):
    return u is not None and u["role"] == "admin"


def is_founder(u):
    email = (db.setting("founder_email", "") or "").strip().lower()
    return bool(u) and bool(email) and u["email"].lower() == email


def seat_codes(u):
    """Foydalanuvchi egallagan (yoki zaxira) o'rinlar kodlari."""
    return {r["code"] for r in db.q("SELECT code FROM seats WHERE owner_id=? OR backup_id=?", (u["id"], u["id"]))}


def is_coo(u):
    return bool(u) and "coo" in {r["code"] for r in db.q("SELECT code FROM seats WHERE owner_id=?", (u["id"],))}


def is_council(u):
    r = rank(u)
    return r is not None and r <= 2


def unit_ids(u):
    return {r["department_id"] for r in db.q("SELECT department_id FROM memberships WHERE user_id=?", (u["id"],))}


# ---------- Kengash paneli ----------
def can_view_council(u):
    return is_admin(u) or is_council(u)


# ---------- Savdo (lid, bitim, mijoz) ----------
def can_view_sales(u):
    r = rank(u)
    return is_admin(u) or (r is not None and r <= 4)


def sales_scope(u):
    """'all' | 'unit' | 'own'"""
    r = rank(u)
    if is_admin(u) or r == 1:
        return "all"
    if r in (2, 3):
        return "unit"
    return "own"


def sees_lead(u, row):
    scope = sales_scope(u)
    if scope == "all":
        return True
    if scope == "unit":
        return row["owner_id"] == u["id"] or row["unit_id"] in unit_ids(u) or row["created_by"] == u["id"]
    return row["owner_id"] == u["id"] or row["created_by"] == u["id"]


def sees_deal(u, row):
    scope = sales_scope(u)
    if scope == "all":
        return True
    if scope == "unit":
        return row["owner_id"] == u["id"] or row["unit_id"] in unit_ids(u)
    return row["owner_id"] == u["id"]


def can_edit_deal(u, row):
    return not is_admin(u) and sees_deal(u, row)


def can_edit_prices(u):
    """Paketlar va narxlarni faqat Asoschi o'zgartiradi."""
    return rank(u) == 1


def can_manage_clients(u):
    return can_view_sales(u) and not is_admin(u)


# ---------- Retainerlar ----------
def can_view_retainers(u):
    r = rank(u)
    return is_admin(u) or (r is not None and r <= 3)


def can_edit_retainers(u):
    r = rank(u)
    return r is not None and r <= 2


# ---------- Pul va tasdiqlar ----------
def can_view_money(u):
    r = rank(u)
    return is_admin(u) or (r is not None and r <= 2)


def money_scope(u):
    """None = hammasi; set = faqat shu birliklar."""
    if is_admin(u) or rank(u) == 1 or is_coo(u):
        return None
    return unit_ids(u)


def can_add_transaction(u):
    r = rank(u)
    return r is not None and r <= 2


def can_request_money(u):
    r = rank(u)
    return r is not None and r <= 4


def approver_for(kind, amount, venture_or_grant=False):
    """Yo'naltirish: chegaradan past -> COO; chegara va undan yuqori -> Asoschi; venture/grant puli -> doim Asoschi.
    Narx/chegirma/marja istisnolari -> Asoschi."""
    if venture_or_grant or kind in ("venture_transfer", "discount", "margin", "price"):
        return "founder"
    return "founder" if amount >= approval_threshold() else "coo"


def approval_threshold():
    from .web import finite_float
    return finite_float(db.setting("approval_threshold", "5000000"), 5000000.0)


def can_decide(u, approval):
    """Admin hech qachon tasdiqlamaydi. Asoschi - hammasini; COO - faqat 'coo' yo'naltirilganlarini."""
    if approval["status"] != "pending" or is_admin(u):
        return False
    if approval["requested_by"] == u["id"] and rank(u) != 1:
        return False
    if rank(u) == 1:
        return True
    return approval["approver"] == "coo" and is_coo(u)


def can_view_approval(u, approval):
    return (can_view_money(u) and money_scope(u) is None) or approval["requested_by"] == u["id"] or can_decide(u, approval)


# ---------- Tashkiliy tuzilma ----------
def can_view_org(u):
    r = rank(u)
    return is_admin(u) or (r is not None and r <= 4)


def can_edit_org(u):
    return rank(u) == 1


def can_view_kpi(u, seat):
    r = rank(u)
    if is_admin(u) or r == 1:
        return True
    if seat["owner_id"] == u["id"] or seat["backup_id"] == u["id"]:
        return True
    return r in (2, 3) and seat["unit_id"] in unit_ids(u)


def can_edit_kpi(u, seat):
    r = rank(u)
    return r == 1 or (r == 2 and seat["unit_id"] in unit_ids(u) and seat["owner_id"] != u["id"]) or (is_coo(u) and seat["owner_id"] != u["id"])


def can_view_pay(u, target_id):
    """Maosh: I - hammasi; II - o'z birligi; III - o'z jamoasi; IV/V - faqat o'ziniki."""
    if u["id"] == target_id or is_admin(u) or rank(u) == 1:
        return True
    if rank(u) in (2, 3):
        return bool(unit_ids(u) & {r["department_id"] for r in db.q("SELECT department_id FROM memberships WHERE user_id=?", (target_id,))})
    return False


def can_log_decision(u):
    return is_council(u)


# ---------- Hisobot shakllari ----------
def daily_report_due(u):
    """Kunlik hisobot: COO -> Asoschi."""
    return is_coo(u)


def weekly_report_due(u):
    """Haftalik hisobot: har bir boshliq (rank II, boshliq o'rni) -> COO."""
    return rank(u) == 2 and not is_coo(u)


# ---------- Venturelar ----------
def can_set_venture_class(u):
    return rank(u) == 1


def is_contributor(u):
    return rank(u) == 5
