"""MOS 2.0: qurilmani Telegram orqali tasdiqlash (ikkinchi bosqich).

Oqim:
  1. Parol to'g'ri (keyinchalik: Cloudflare Access email kodi).
  2. Qurilma ishonchli bo'lsa (oxirgi 7 kun ichida tasdiqlangan, bekor qilinmagan) - darhol kiradi.
  3. Aks holda kirish so'rovi yaratiladi: saytda 2 xonali raqam ko'rinadi, botga esa 3 ta raqamli tugma
     va "Men emasman" boradi. Xodim saytdagi raqamni tanlaydi (raqamni moslashtirish: o'ylamasdan bosib
     yuborishning oldini oladi). Sayt har 2 soniyada holatni so'raydi.
  4. 2 daqiqada javob bo'lmasa - so'rov jimgina eskiradi.
  5. "Men emasman": so'rov bloklanadi, o'sha qurilma bekor qilinadi va uning sessiyalari yopiladi, asoschi va
     rahbariyatga ogohlantirish boradi (parol bilingan - uni darhol almashtirish kerak).

Qurilma: brauzerdagi tasodifiy token (HttpOnly cookie), bazada xeshi. Fingerprint emas - u ishonchsiz.
Rejim (sozlama device_approval):
  off      - tasdiqlash yo'q (faqat parol)
  linked   - Telegram ulangan xodimlar uchun majburiy, ulanmaganlar parol bilan kiradi (o'tish davri)
  required - hamma uchun majburiy; Telegram ulanmagan xodim kira olmaydi
"""
import random
import re
import secrets
import time

from . import db, telegram
from .web import set_cookie

TRUST_DAYS = 7
REQUEST_TTL = 120
DEVICE_COOKIE = "mos_dev"
REQUEST_COOKIE = "mos_lr"
MODES = ("off", "linked", "required")


def mode():
    m = db.setting("device_approval", "linked")
    return m if m in MODES else "linked"


def _h(v):
    return telegram._h("dev:" + str(v))


# ---------------- Qurilma ----------------
def label_of(ua):
    """User-Agent dan qisqa nom: "Chrome, Windows"."""
    ua = ua or ""
    browser = next((n for rx, n in ((r"Edg/", "Edge"), (r"OPR/|Opera", "Opera"), (r"YaBrowser", "Yandex"),
                                    (r"Firefox/", "Firefox"), (r"Chrome/", "Chrome"), (r"Safari/", "Safari"))
                    if re.search(rx, ua)), "Brauzer")
    osn = next((n for rx, n in ((r"iPhone", "iPhone"), (r"iPad", "iPad"), (r"Android", "Android"), (r"Windows", "Windows"),
                                (r"Mac OS X|Macintosh", "macOS"), (r"Linux", "Linux")) if re.search(rx, ua)), "")
    return f"{browser}, {osn}" if osn else browser


def city_of(req):
    """Shahar: Cloudflare orqasida CF-IPCity / CF-IPCountry sarlavhalaridan. Hozircha bo'lmasa - IP."""
    c = (req.environ.get("HTTP_CF_IPCITY") or "").strip()
    country = (req.environ.get("HTTP_CF_IPCOUNTRY") or "").strip()
    return ", ".join(x for x in (c, country) if x)[:80]


def _cookie_token(req):
    tok = req.cookies.get(DEVICE_COOKIE, "")
    return tok if re.fullmatch(r"[A-Za-z0-9_-]{30,60}", tok or "") else ""


def device_for(req, user_id, create=True):
    """Shu brauzerning shu xodim uchun qurilma yozuvi. Cookie bo'lmasa yangisi beriladi (1 yil)."""
    tok = _cookie_token(req)
    if not tok:
        if not create:
            return None
        tok = secrets.token_urlsafe(32)
        set_cookie(req, DEVICE_COOKIE, tok, max_age=365 * 24 * 3600)
    ua = (req.environ.get("HTTP_USER_AGENT") or "")[:300]
    row = db.q1("SELECT * FROM devices WHERE token_hash=? AND user_id=?", (_h(tok), user_id))
    now = db.now()
    if row:
        db.ex("UPDATE devices SET last_seen=?, user_agent=?, ip=?, city=? WHERE id=?",
              (now, ua, req.ip or "", city_of(req), row["id"]))
        return db.q1("SELECT * FROM devices WHERE id=?", (row["id"],))
    if not create:
        return None
    did = db.ex("""INSERT INTO devices(user_id, token_hash, label, user_agent, ip, city, first_seen, last_seen)
                   VALUES (?,?,?,?,?,?,?,?)""", (user_id, _h(tok), label_of(ua), ua, req.ip or "", city_of(req), now, now))
    return db.q1("SELECT * FROM devices WHERE id=?", (did,))


def is_trusted(dev):
    return bool(dev) and not dev["revoked_at"] and (dev["trusted_until"] or 0) > time.time()


def needs_approval(u):
    """Bu xodim uchun yangi qurilmada Telegram tasdig'i kerakmi. 'blocked' - kira olmaydi (Telegram ulanmagan)."""
    m = mode()
    if m == "off" or not telegram.enabled():
        return False
    if telegram.is_linked(u["id"]):
        return True
    return "blocked" if m == "required" else False


def revoke_user(user_id, by_user_id=None):
    """Admin: "Hamma joydan chiqarish" - barcha sessiyalar yopiladi, barcha qurilmalar qayta tasdiq talab qiladi."""
    db.ex("DELETE FROM sessions WHERE user_id=?", (user_id,))
    db.ex("UPDATE devices SET revoked_at=?, trusted_until=0 WHERE user_id=? AND revoked_at IS NULL", (db.now(), user_id))
    db.ex("UPDATE login_requests SET status='expired', decided_at=? WHERE user_id=? AND status='pending'", (time.time(), user_id))
    db.audit(by_user_id or user_id, "Session", user_id, None, {"event": "logout_everywhere"})


# ---------------- Kirish so'rovi ----------------
def _numbers(correct):
    pool = [n for n in range(10, 100) if n != correct]
    opts = random.SystemRandom().sample(pool, 2) + [correct]
    random.SystemRandom().shuffle(opts)
    return opts


def start_request(req, u, dev, next_url="/"):
    """So'rov yaratadi va botga yuboradi. ticket - brauzer cookie'siga (faqat shu brauzer kutadi va kiradi)."""
    now = time.time()
    db.ex("UPDATE login_requests SET status='expired', decided_at=? WHERE user_id=? AND device_id=? AND status='pending'",
          (now, u["id"], dev["id"]))
    ticket = secrets.token_urlsafe(32)
    number = secrets.randbelow(90) + 10
    lid = db.ex("""INSERT INTO login_requests(user_id, device_id, ticket_hash, number, created_at, ip, city, device_label, next_url, chat_id)
                   VALUES (?,?,?,?,?,?,?,?,?,?)""",
                (u["id"], dev["id"], _h(ticket), number, now, req.ip or "", dev["city"] or "", dev["label"] or "",
                 next_url, telegram.chat_of(u["id"])))
    set_cookie(req, REQUEST_COOKIE, ticket, max_age=REQUEST_TTL + 60)
    db.audit(u["id"], "Session", u["id"], None, {"event": "login_request", "request": lid, "device": dev["id"], "ip": req.ip})
    text = ("Yangi kirish so'rovi\n\n"
            f"Qurilma: {dev['label'] or '-'}\n"
            f"Joy: {dev['city'] or req.ip or '-'}\n"
            f"Vaqt: {db.local_now().strftime('%d.%m.%Y %H:%M')}\n\n"
            "Bu siz bo'lsangiz, saytda ko'rsatilgan raqamni tanlang.")
    kb = {"inline_keyboard": [[{"text": str(n), "callback_data": f"lr:{lid}:{n}"} for n in _numbers(number)],
                              [{"text": "Men emasman", "callback_data": f"lr:{lid}:no"}]]}
    res = telegram.send_user(u["id"], text, kb, wait=True)
    if res and res.get("message_id"):
        db.ex("UPDATE login_requests SET message_id=? WHERE id=?", (res["message_id"], lid))
    return ticket


def by_ticket(ticket):
    if not ticket or len(ticket) > 100:
        return None
    r = db.q1("SELECT * FROM login_requests WHERE ticket_hash=?", (_h(ticket),))
    if r and r["status"] == "pending" and time.time() - r["created_at"] > REQUEST_TTL:
        _expire(r)
        r = db.q1("SELECT * FROM login_requests WHERE id=?", (r["id"],))
    return r


def _expire(r):
    cur = db.get().execute("UPDATE login_requests SET status='expired', decided_at=? WHERE id=? AND status='pending'",
                           (time.time(), r["id"]))
    db.get().commit()
    if cur.rowcount == 1:
        telegram.edit_message(r["chat_id"], r["message_id"], "Kirish so'rovi muddati tugadi.")


def expire_old():
    """Javobsiz qolgan so'rovlarni yopadi (bot oqimi va eslatmalar oqimidan chaqiriladi)."""
    for r in db.q("SELECT * FROM login_requests WHERE status='pending' AND created_at < ?", (time.time() - REQUEST_TTL,)):
        _expire(r)


def finish(ticket):
    """Tasdiqlangan so'rovni bir marta "ishlatadi": qurilma 7 kunga ishonchli bo'ladi. So'rov yozuvini qaytaradi."""
    r = by_ticket(ticket)
    if not r or r["status"] != "approved":
        return None
    cur = db.get().execute("UPDATE login_requests SET status='used' WHERE id=? AND status='approved'", (r["id"],))
    db.get().commit()
    if cur.rowcount != 1:
        return None
    db.ex("UPDATE devices SET approved_at=?, trusted_until=?, revoked_at=NULL WHERE id=?",
          (db.now(), time.time() + TRUST_DAYS * 86400, r["device_id"]))
    return r


def cancel(ticket):
    r = by_ticket(ticket)
    if r and r["status"] == "pending":
        _expire(r)


# ---------------- Botdagi tugmalar ----------------
def _alert_recipients(user_id):
    """"Men emasman" ogohlantirishi: asoschi va rahbariyat (executive), o'zidan tashqari."""
    ids = {x["id"] for x in db.q("SELECT id FROM users WHERE is_active=1 AND role='executive'")}
    f = db.q1("SELECT id FROM users WHERE lower(email)=lower(?) AND is_active=1", (db.setting("founder_email", "") or "",))
    if f:
        ids.add(f["id"])
    return sorted(ids)


def deny(r, reason="denied"):
    """So'rov bloklanadi, qurilma bekor qilinadi, uning sessiyalari yopiladi."""
    db.ex("UPDATE login_requests SET status=?, decided_at=? WHERE id=?", (reason, time.time(), r["id"]))
    db.ex("UPDATE devices SET revoked_at=?, trusted_until=0 WHERE id=?", (db.now(), r["device_id"]))
    db.ex("DELETE FROM sessions WHERE device_id=?", (r["device_id"],))
    db.audit(r["user_id"], "Session", r["user_id"], None,
             {"event": "login_" + reason, "request": r["id"], "device": r["device_id"], "ip": r["ip"]})
    if reason != "denied":
        return
    u = db.q1("SELECT full_name, email FROM users WHERE id=?", (r["user_id"],))
    text = ("Xavfsizlik ogohlantirishi\n\n"
            f"{u['full_name']} ({u['email']}) kirish so'rovini rad etdi: \"Men emasman\".\n"
            f"Qurilma: {r['device_label'] or '-'}\nJoy: {r['city'] or r['ip'] or '-'}\n"
            f"Vaqt: {db.local_now().strftime('%d.%m.%Y %H:%M')}\n\n"
            "Demak, kimdir bu xodimning parolini biladi. Paroli darhol almashtirilsin; keyinchalik (Cloudflare bilan) - email paroli.")
    for uid in _alert_recipients(r["user_id"]):
        if uid != r["user_id"]:
            db.notify(uid, f"Xavfsizlik: {u['full_name']} kirish so'rovini rad etdi", f"/users/{r['user_id']}/edit", tg_text=text)


def handle_callback(cq):
    """Telegram tugmasi: lr:<id>:<raqam|no>. Faqat so'rov egasining chatidan qabul qilinadi."""
    data = cq.get("data") or ""
    sender = (cq.get("from") or {}).get("id")
    msg = cq.get("message") or {}
    chat_id = (msg.get("chat") or {}).get("id")
    m = re.fullmatch(r"lr:(\d+):(\d{2}|no)", data)
    if not m or sender is None or sender != chat_id:
        telegram.answer_callback(cq.get("id"), "")
        return None
    r = db.q1("SELECT * FROM login_requests WHERE id=?", (int(m.group(1)),))
    owner_chat = telegram.chat_of(r["user_id"]) if r else ""
    if not r or not owner_chat or owner_chat != str(sender) or r["chat_id"] != str(sender):
        telegram.answer_callback(cq.get("id"), telegram.NOT_STAFF)
        return None
    if r["status"] == "pending" and time.time() - r["created_at"] > REQUEST_TTL:
        _expire(r)
        r = db.q1("SELECT * FROM login_requests WHERE id=?", (r["id"],))
    if r["status"] != "pending":
        telegram.answer_callback(cq.get("id"), "Bu so'rov allaqachon yopilgan.")
        return "closed"
    choice = m.group(2)
    if choice == "no":
        deny(r, "denied")
        telegram.edit_message(chat_id, msg.get("message_id"),
                              "Kirish so'rovi rad etildi. Rahbariyatga xabar berildi.\n\n"
                              "Parolingizni bilgan kishi bor. Uni darhol almashtiring: MOS - Profil - Parolni almashtirish.")
        telegram.answer_callback(cq.get("id"), "Rad etildi")
        return "denied"
    if int(choice) != r["number"]:
        deny(r, "rejected")
        telegram.edit_message(chat_id, msg.get("message_id"),
                              "Raqam mos kelmadi, so'rov bekor qilindi. Saytda qaytadan kiring.")
        telegram.answer_callback(cq.get("id"), "Raqam mos kelmadi")
        return "rejected"
    cur = db.get().execute("UPDATE login_requests SET status='approved', decided_at=? WHERE id=? AND status='pending'",
                           (time.time(), r["id"]))
    db.get().commit()
    if cur.rowcount == 1:
        db.audit(r["user_id"], "Session", r["user_id"], None, {"event": "login_approved", "request": r["id"], "device": r["device_id"]})
        telegram.edit_message(chat_id, msg.get("message_id"), f"Kirish tasdiqlandi.\nQurilma: {r['device_label'] or '-'}")
        telegram.answer_callback(cq.get("id"), "Tasdiqlandi")
        return "approved"
    telegram.answer_callback(cq.get("id"), "Bu so'rov allaqachon yopilgan.")
    return "closed"
