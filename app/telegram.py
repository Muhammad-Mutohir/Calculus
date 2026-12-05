"""MOS Telegram boti: hisobni ulash, kirishni tasdiqlash, bildirishnomalar, ertalabki va juma xabarlari.

Xavfsizlik qoidalari (ma'lumot begona odamga ketmasligi uchun):
  1. Chat ID qo'lda yozilmaydi. Ulash faqat bir martalik havola orqali: admin taklifi (24 soat) yoki xodimning
     o'zi profilidan olgan havola (10 daqiqa). Bot chatni aynan havola egasiga bog'laydi va tokenni yo'q qiladi.
  2. Faqat shaxsiy chat. Bitta chat - bitta xodim (bazada UNIQUE indeks).
  3. Bot faqat ulangan chatlarga javob beradi. Boshqalarga: "Bu bot faqat M Company xodimlari uchun."
  4. Kirishni tasdiqlash tugmasi faqat so'rov egasining chatidan qabul qilinadi (devices.py).
  5. O'chirilgan (is_active=0) xodimga hech narsa yuborilmaydi.
  6. Xabarlar oddiy matn: emoji, undov belgisi yo'q, "siz" bilan.

Bot fon oqimida getUpdates (long polling) orqali ishlaydi: ochiq webhook manzili kerak emas, shuning uchun
keyinchalik sayt Cloudflare Access orqasiga yashirilganda ham bot ishlayveradi.
Muhim: bu token uchun boshqa dastur getUpdates ishlatmasligi kerak (Falco OS boti alohida bo'lsin).
"""
import hashlib
import hmac
import json
import secrets
import threading
import time
import traceback
import urllib.request

from . import config, db

SELF_LINK_TTL = 10 * 60          # xodimning o'zi profilidan olgan havola
INVITE_TTL = 24 * 3600           # admin taklif havolasi
NOT_STAFF = "Bu bot faqat M Company xodimlari uchun."

_state = {"username": "", "token": "", "offset": 0}


# ---------------- Telegram API ----------------
def _token():
    return (db.setting("telegram_bot_token", "") or "").strip()


def _api(method, payload=None, timeout=10):
    """Telegram Bot API chaqiruvi. Xatoda None (tizim ishlashda davom etadi). Testlarda almashtiriladi."""
    token = _token()
    if not token:
        return None
    try:
        data = json.dumps(payload or {}).encode()
        req = urllib.request.Request(f"https://api.telegram.org/bot{token}/{method}", data=data,
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            out = json.loads(r.read().decode())
        return out.get("result") if out.get("ok") else None
    except Exception:  # noqa: BLE001
        return None


def site_button(text="MOS'ni ochish", path="/"):
    """URL tugmasi (web-app emas: Telegram ichidagi brauzerda alohida cookie va har safar qayta tasdiq bo'lardi)."""
    url = (config.SITE_URL or "").rstrip("/")
    if not url.startswith("https://"):
        return None
    return {"inline_keyboard": [[{"text": text, "url": url + path}]]}


def _send_chat(chat_id, text, markup=None):
    payload = {"chat_id": chat_id, "text": text[:4000], "disable_web_page_preview": True}
    if markup:
        payload["reply_markup"] = markup
    return _api("sendMessage", payload)


def _send_async(chat_id, text, markup=None):
    threading.Thread(target=_send_chat, args=(chat_id, text, markup), daemon=True).start()


def edit_message(chat_id, message_id, text):
    """Xabar matnini almashtiradi va tugmalarni olib tashlaydi (so'rov yopilganda)."""
    if chat_id and message_id:
        _api("editMessageText", {"chat_id": chat_id, "message_id": message_id, "text": text[:4000],
                                 "reply_markup": {"inline_keyboard": []}})


def answer_callback(cq_id, text=""):
    _api("answerCallbackQuery", {"callback_query_id": cq_id, "text": text[:190]})


def bot_username():
    """Botning @username i (havola uchun)."""
    if _state["username"] and _state["token"] == _token():
        return _state["username"]
    me = _api("getMe", timeout=6)
    if me and me.get("username"):
        _state["username"], _state["token"] = me["username"], _token()
    return _state["username"]


def enabled():
    return bool(_token())


# ---------------- Xodimning ulangan chati ----------------
def chat_of(user_id):
    """Faqat bot orqali tasdiqlangan, faol xodimning chati."""
    if not user_id:
        return ""
    u = db.q1("SELECT telegram_chat_id, tg_linked_at FROM users WHERE id=? AND is_active=1", (user_id,))
    if not u or not u["tg_linked_at"]:
        return ""
    return (u["telegram_chat_id"] or "").strip()


def is_linked(user_id):
    return bool(chat_of(user_id))


def send_user(user_id, text, markup=None, wait=False):
    """Xodimga xabar. wait=True - javobni kutadi (message_id kerak bo'lganda), aks holda fon oqimida."""
    if not enabled():
        return None
    chat = chat_of(user_id)
    if not chat:
        return None
    if wait:
        return _send_chat(chat, text, markup) or {}
    _send_async(chat, text, markup)
    return {}


def send_once(key, user_id, text, markup=None):
    """Bir xil xabarni (ertalabki, juma, dayjest) qayta yubormaydi."""
    cur = db.get().execute("INSERT OR IGNORE INTO tg_sent(key, sent_at) VALUES (?,?)", (key, db.now()))
    db.get().commit()
    if cur.rowcount != 1:
        return False
    return send_user(user_id, text, markup) is not None


def notify_user(user_id, text, nid=None):
    """db.notify dan chaqiriladi: xodim xabarnomalarni yoqqan bo'lsa Telegram'ga ham yuboradi."""
    if not enabled():
        return False
    u = db.q1("SELECT tg_notify FROM users WHERE id=?", (user_id,))
    if not u or not u["tg_notify"]:
        return False
    markup = site_button("Ochish", f"/notifications/{nid}") if nid else None
    return send_user(user_id, text, markup) is not None


# ---------------- Ulash ----------------
def _h(value):
    """Token uchun xesh (maxfiy kalit bilan): baza o'g'irlansa ham havolani tiklab bo'lmaydi."""
    return hmac.new(config.secret_key().encode(), str(value).encode(), hashlib.sha256).hexdigest()


def create_link(user_id, ttl=SELF_LINK_TTL):
    """Bir martalik ulash havolasi: https://t.me/<bot>?start=<token>. Bot nomi aniqlanmasa - None.
    Yangi havola shu xodimning oldingi havolalarini bekor qiladi."""
    name = bot_username()
    if not name:
        return None
    now = time.time()
    db.ex("DELETE FROM tg_links WHERE expires_at < ? OR user_id=?", (now, user_id))
    tok = secrets.token_urlsafe(24)       # 32 belgi, faqat [A-Za-z0-9_-] (Telegram start parametri talabi)
    db.ex("INSERT INTO tg_links(token_hash, user_id, expires_at) VALUES (?,?,?)", (_h(tok), user_id, now + ttl))
    return f"https://t.me/{name}?start={tok}"


def unlink(user_id, by_user_id=None, notify_chat=True):
    u = db.q1("SELECT telegram_chat_id FROM users WHERE id=?", (user_id,))
    chat = (u["telegram_chat_id"] if u else "") or ""
    db.ex("UPDATE users SET telegram_chat_id='', tg_linked_at=NULL, tg_2fa=0 WHERE id=?", (user_id,))
    db.ex("DELETE FROM tg_links WHERE user_id=?", (user_id,))
    db.audit(by_user_id or user_id, "Telegram", user_id, {"linked": bool(chat)}, {"linked": False})
    if chat and notify_chat:
        _send_async(chat, "MOS hisobingiz bu Telegram'dan uzildi. Endi bu chatga xabar kelmaydi.")


def _mask_email(email):
    local, _, dom = (email or "").partition("@")
    return (local[:2] + "***@" + dom) if dom else "***"


def _link_chat(chat_id, token):
    """/start <token> : havola egasini shu chatga bog'laydi. Javob matnini qaytaradi."""
    now = time.time()
    row = db.q1("SELECT * FROM tg_links WHERE token_hash=?", (_h(token),))
    db.ex("DELETE FROM tg_links WHERE token_hash=? OR expires_at < ?", (_h(token), now))   # bir martalik
    if not row or row["expires_at"] < now:
        return "Havola eskirgan yoki noto'g'ri. Yangi havola uchun bo'lim rahbaringizga murojaat qiling."
    u = db.q1("SELECT * FROM users WHERE id=? AND is_active=1", (row["user_id"],))
    if not u:
        return NOT_STAFF
    other = db.q1("SELECT id FROM users WHERE telegram_chat_id=? AND id!=?", (str(chat_id), u["id"]))
    if other:
        return ("Bu Telegram hisob MOS'da boshqa xodimga ulangan. Bitta Telegram faqat bitta xodimga ulanadi. "
                "Bo'lim rahbaringizga murojaat qiling.")
    old_chat = (u["telegram_chat_id"] or "").strip()
    db.ex("UPDATE users SET telegram_chat_id=?, tg_linked_at=?, tg_notify=1 WHERE id=?", (str(chat_id), db.now(), u["id"]))
    db.audit(u["id"], "Telegram", u["id"], {"linked": bool(old_chat)}, {"linked": True})
    if old_chat and old_chat != str(chat_id):
        _send_async(old_chat, "MOS hisobingiz boshqa Telegram'ga ulandi. Bu chatga endi xabar kelmaydi.")
    db.ex("INSERT INTO notifications(user_id, text, link, created_at) VALUES (?,?,?,?)",
          (u["id"], "Telegram ulandi", "/me", db.now()))
    return (f"MOS hisobingiz ulandi. Endi kirish so'rovlari shu yerga keladi.\n\n"
            f"Hisob: {u['full_name']} ({_mask_email(u['email'])})\n\n"
            "Telegram sozlamalarida ikki bosqichli parolni (Two-Step Verification) yoqing: "
            "busiz tasdiqlash SIM-kartangizdek himoyalangan bo'ladi.")


def _help():
    contact = db.setting("help_contact", "") or "Kirish va hisob bo'yicha: COO. Texnik muammo: Tech bo'limi."
    return f"MOS boti.\n\n/bugun - bugungi vazifalaringiz\n/yordam - kimga murojaat qilish\n\n{contact}"


def _today_text(u):
    from . import rituals
    return rituals.today_text(u)


def handle_update(upd):
    """Bitta Telegram yangilanishini qayta ishlaydi. Javob matni (yoki None) qaytaradi va yuboradi."""
    if upd.get("callback_query"):
        from . import devices
        return devices.handle_callback(upd["callback_query"])
    msg = upd.get("message") or {}
    chat = msg.get("chat") or {}
    sender = msg.get("from") or {}
    text = (msg.get("text") or "").strip()
    if not msg or chat.get("type") != "private" or sender.get("is_bot") or not text:
        return None                      # guruh, kanal, bot yoki matnsiz xabar - e'tiborsiz
    chat_id = chat.get("id")
    if not isinstance(chat_id, int) or chat_id != sender.get("id"):
        return None
    cmd, _, arg = text.partition(" ")
    cmd = cmd.split("@")[0].lower()
    arg = arg.strip()
    me = db.q1("SELECT * FROM users WHERE telegram_chat_id=? AND tg_linked_at IS NOT NULL AND is_active=1", (str(chat_id),))
    if cmd == "/start" and arg:
        if len(arg) > 64 or not all(c.isalnum() or c in "_-" for c in arg):
            reply = NOT_STAFF
        else:
            reply = _link_chat(chat_id, arg)
    elif not me:
        reply = NOT_STAFF
    elif cmd == "/touch" and _is_ledger_founder(me):
        # Founder Time Ledger: faqat asoschi. Boshqalarga buyruq yo'qdek - oddiy yordam matni, hech narsa yozilmaydi
        from . import ledger
        reply = ledger.handle_touch_command(me, arg, msg.get("date"))
    elif cmd == "/bugun":
        reply = _today_text(me)
    elif cmd == "/start":
        reply = f"Hisobingiz ulangan: {me['full_name']}.\n\n" + _help()
    else:
        reply = _help()
    _send_chat(chat_id, reply, site_button() if me and cmd == "/bugun" else None)
    return reply


def _is_ledger_founder(user):
    from . import ledger
    return ledger.is_founder(user)


# ---------------- Fon oqimi (long polling) ----------------
def poll_forever():
    """run.py dan fon oqimida ishga tushiriladi. Token bo'lmasa kutib turadi, xatoda qayta urinadi."""
    from . import devices
    last_token = None
    while True:
        try:
            token = _token()
            if not token:
                time.sleep(30)
                continue
            if token != last_token:
                _api("deleteWebhook", {"drop_pending_updates": False})
                _api("setMyCommands", {"commands": [{"command": "bugun", "description": "Bugungi vazifalar"},
                                                     {"command": "yordam", "description": "Kimga murojaat qilish"}]})
                _state["username"] = ""
                bot_username()
                last_token = token
            devices.expire_old()
            updates = _api("getUpdates", {"offset": _state["offset"], "timeout": 25,
                                          "allowed_updates": ["message", "callback_query"]}, timeout=35)
            if updates is None:
                time.sleep(5)
                continue
            for upd in updates:
                _state["offset"] = max(_state["offset"], int(upd.get("update_id", 0)) + 1)
                try:
                    handle_update(upd)
                except Exception:  # noqa: BLE001
                    traceback.print_exc()
                    db.get().rollback()
        except Exception:  # noqa: BLE001
            traceback.print_exc()
            time.sleep(5)
