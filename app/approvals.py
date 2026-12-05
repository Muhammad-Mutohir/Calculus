"""Tasdiqlar (v2): yaratish, kimga yo'naltirish va qaror. Har bir qaror qarorlar jurnaliga ham yoziladi."""
from . import db, perms_v2


def approver_users(approver):
    """'founder' -> asoschi; 'coo' -> COO o'rni egasi (yo'q bo'lsa - asoschi)."""
    ids = []
    if approver == "coo":
        ids = [r["owner_id"] for r in db.q("SELECT owner_id FROM seats WHERE code='coo' AND owner_id IS NOT NULL")]
    if not ids:
        email = (db.setting("founder_email", "") or "").lower()
        ids = [r["id"] for r in db.q("SELECT id FROM users WHERE lower(email)=? AND is_active=1", (email,))]
    return ids


def create(kind, title, amount, requested_by, entity="", entity_id=None, venture_or_grant=False, note=""):
    approver = perms_v2.approver_for(kind, amount, venture_or_grant)
    aid = db.ex("""INSERT INTO approvals(kind, amount, title, requested_by, approver, note, entity, entity_id, created_at)
                   VALUES (?,?,?,?,?,?,?,?,?)""", (kind, amount, title, requested_by, approver, note, entity, entity_id, db.now()))
    db.audit(requested_by, "Approval", aid, None, {"kind": kind, "amount": amount, "approver": approver, "title": title})
    for uid in approver_users(approver):
        if uid != requested_by:
            db.notify(uid, f"Tasdiq kerak: {title}", f"/money/approvals/{aid}",
                      tg_text=f"Tasdiq kerak: {title} ({amount:,.0f} so'm)".replace(",", " "))
    return aid


def decide(u, appr, ok, note=""):
    status = "approved" if ok else "rejected"
    db.ex("UPDATE approvals SET status=?, decided_by=?, decided_at=?, note=CASE WHEN ?='' THEN note ELSE ? END WHERE id=?",
          (status, u["id"], db.now(), note, note, appr["id"]))
    db.audit(u["id"], "Approval", appr["id"], {"status": appr["status"]}, {"status": status, "note": note})
    db.ex("""INSERT INTO decisions(text, decided_by, decided_on, approval_id, created_by, created_at) VALUES (?,?,?,?,?,?)""",
          (f"{'Tasdiqlandi' if ok else 'Rad etildi'}: {appr['title']}", u["id"], db.today(), appr["id"], u["id"], db.now()))
    # Bog'liq yozuvni yangilash
    if appr["entity"] == "transaction" and appr["entity_id"]:
        db.ex("UPDATE transactions SET status=? WHERE id=? AND status='pending'", ("posted" if ok else "rejected", appr["entity_id"]))
    if appr["entity"] == "request" and appr["entity_id"]:
        from . import rq2   # 2.45: tasdiqlansa - Moliya boshlig'i tayinlaydi (bosqich "Yangi"), rad etilsa - yopiladi
        rq2.after_approval(appr["entity_id"], ok)
    if appr["requested_by"] and appr["requested_by"] != u["id"]:
        db.notify(appr["requested_by"], f"{'Tasdiqlandi' if ok else 'Rad etildi'}: {appr['title']}", f"/money/approvals/{appr['id']}")


def pending_for(u):
    """Foydalanuvchi qaror qilishi kerak bo'lgan tasdiqlar."""
    return [a for a in db.q("SELECT * FROM approvals WHERE status='pending' ORDER BY id") if perms_v2.can_decide(u, a)]
