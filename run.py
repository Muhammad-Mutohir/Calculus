#!/usr/bin/env python3
"""M Company OS ni ishga tushirish.

  python3 run.py                 -> serverni ishga tushiradi (http://localhost:8000)
  python3 run.py --port 8010     -> boshqa portda
  python3 run.py seed --reset    -> bazani tozalab, demo ma'lumotlarni qayta yozadi
  python3 run.py passwd EMAIL    -> xodim parolini almashtirish
  python3 run.py remind          -> vaqti kelgan eslatmalarni bir marta yuborish (cron uchun)
"""
import argparse
import getpass
import socketserver
import sys
import threading
import time
import traceback
from wsgiref.simple_server import WSGIRequestHandler, WSGIServer, make_server

from app import application, config, db, reminders, rituals, seed, telegram
from app.i18n import t
from app.security import password_problem
from app.web import hash_password


class ThreadingWSGIServer(socketserver.ThreadingMixIn, WSGIServer):
    daemon_threads = True


class QuietHandler(WSGIRequestHandler):
    # Server versiyasi (Python, wsgiref) sarlavhada oshkor qilinmaydi
    server_version = "M-OS"
    sys_version = ""

    def log_message(self, fmt, *args):
        if "/static/" not in (args[0] if args else ""):
            sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))


def reminder_loop():
    """Har daqiqada vaqti kelgan eslatmalarni yuboradi (kalendar va kartalar)."""
    while True:
        try:
            reminders.run_due()
            reminders.run_v2()  # v2: hisobot eslatmalari va haftalik dayjest
            rituals.run_due()   # MOS 2.0: ertalabki xabar, juma "Hafta yakuni", eskirgan kirish so'rovlari
            reminders.run_request_sla()   # 2.14: javob muddati o'tgan so'rovlar -> COO
            reminders.run_escalation()    # 2.18: muddati o'tgan vazifa: ijrochi -> boshliq -> COO
            reminders.run_blocked_report()  # 2.18: 48 soatdan ortiq bloklanganlar -> COO (kuniga bir marta)
        except Exception:
            traceback.print_exc()
            db.get().rollback()  # xatodan keyin baza qulflanib qolmasin
        time.sleep(60)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("cmd", nargs="?", default="serve", choices=["serve", "seed", "passwd", "remind", "createadmin"])
    p.add_argument("email", nargs="?")
    p.add_argument("name", nargs="?")
    p.add_argument("--host", default=config.HOST)
    p.add_argument("--port", type=int, default=config.PORT)
    p.add_argument("--reset", action="store_true")
    a = p.parse_args()

    db.init()
    if a.cmd == "seed":
        if a.reset:
            seed.reset()
        print("Demo ma'lumotlar yozildi." if seed.run() else "Bazada ma'lumot bor. Tozalash uchun: python3 run.py seed --reset")
        return
    if a.cmd == "remind":
        print(f"Yuborilgan eslatmalar: {reminders.run_due()}")
        return
    if a.cmd == "createadmin":
        seed.bootstrap()
        email = (a.email or "").strip().lower()
        name = (a.name or "").strip() or "Administrator"
        if "@" not in email or db.q1("SELECT 1 FROM users WHERE lower(email)=?", (email,)):
            sys.exit("Email noto'g'ri yoki band.")
        pw = getpass.getpass("Parol (kamida 10 belgi, katta-kichik harf va raqam): ")
        problem = password_problem(pw, email)
        if problem:
            sys.exit(t("uz", problem))
        if pw != getpass.getpass("Takrorlang: "):
            sys.exit("Parollar bir xil emas.")
        uid = db.ex("""INSERT INTO users(full_name, email, role, password_hash, first_name, last_name, created_at)
                       VALUES (?,?,?,?,?,?,?)""", (name, email, "admin", hash_password(pw), name.partition(" ")[0], name.partition(" ")[2], db.now()))
        db.audit(None, "User", uid, None, {"event": "createadmin", "email": email})
        print(f"Administrator yaratildi: {email}. Endi tizimga kirib, Asoschini (rank I) qo'shing va Sozlamalarda founder_email ni belgilang.")
        return
    if a.cmd == "passwd":
        u = db.q1("SELECT id FROM users WHERE lower(email)=?", ((a.email or "").lower(),))
        if not u:
            sys.exit("Bunday email topilmadi.")
        pw = getpass.getpass("Yangi parol (kamida 10 belgi, katta-kichik harf va raqam): ")
        problem = password_problem(pw, a.email or "")
        if problem:
            sys.exit(t("uz", problem))
        if pw != getpass.getpass("Takrorlang: "):
            sys.exit("Parollar bir xil emas.")
        db.ex("UPDATE users SET password_hash=? WHERE id=?", (hash_password(pw), u["id"]))
        db.ex("DELETE FROM sessions WHERE user_id=?", (u["id"],))
        print("Parol almashtirildi.")
        return
    if config.DEMO:
        if seed.run():
            print("Demo rejim (MOS_DEMO=1): demo ma'lumotlar yozildi (parol: demo1234). Serverda ishlatmang!")
    elif seed.bootstrap():
        print("Toza baza tayyor. Administrator yarating:  python3 run.py createadmin admin@kompaniya.uz \"Ism Familiya\"")
    threading.Thread(target=reminder_loop, daemon=True).start()
    threading.Thread(target=telegram.poll_forever, daemon=True).start()   # Telegram bot (token bo'lsa)
    httpd = make_server(a.host, a.port, application, server_class=ThreadingWSGIServer, handler_class=QuietHandler)
    print(f"M Company OS ishlayapti: http://localhost:{a.port}  (to'xtatish: Ctrl+C)")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nTo'xtatildi.")


if __name__ == "__main__":
    main()
