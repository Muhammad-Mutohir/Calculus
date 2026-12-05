"""Yuklangan fayllar: tekshirish, saqlash, o'chirish.

Xavfsizlik:
  - Faqat ruxsat etilgan turlar; tur fayl NOMIGA emas, MAZMUNIGA (sehrli baytlar) qarab tekshiriladi.
    SVG, HTML, JS, EXE va boshqalar qabul qilinmaydi.
  - Diskda tasodifiy nom (token) bilan, ommaviy static papkadan TASHQARIDA (data/uploads), faqat egasi o'qiydi.
  - Fayl faqat /files/<token> orqali, ruxsat tekshirilgandan keyin beriladi (views_files.py).
  - Hajm chegarasi: rasm - 5 MB, fayl - MOS_UPLOAD_MAX_MB (standart 10 MB); bitta so'rovda 5 tagacha fayl.
"""
import hashlib
import os
import re
import secrets
import unicodedata

from . import config, db

IMAGE_MAX = 5 * 1024 * 1024
MAX_FILES = 5
IMAGE_MIME = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "gif": "image/gif", "webp": "image/webp"}
_OOXML = "application/vnd.openxmlformats-officedocument."
FILE_MIME = {
    **IMAGE_MIME,
    "pdf": "application/pdf",
    "docx": _OOXML + "wordprocessingml.document", "xlsx": _OOXML + "spreadsheetml.sheet",
    "pptx": _OOXML + "presentationml.presentation",
    "doc": "application/msword", "xls": "application/vnd.ms-excel", "ppt": "application/vnd.ms-powerpoint",
    "zip": "application/zip", "txt": "text/plain; charset=utf-8", "csv": "text/csv; charset=utf-8",
}
# Kengaytma -> mazmunda bo'lishi kerak bo'lgan tur
_EXPECT = {"png": "png", "jpg": "jpg", "jpeg": "jpg", "gif": "gif", "webp": "webp", "pdf": "pdf",
           "docx": "zip", "xlsx": "zip", "pptx": "zip", "zip": "zip", "doc": "ole", "xls": "ole", "ppt": "ole",
           "txt": "text", "csv": "text"}
ACCEPT_IMAGE = "image/png,image/jpeg,image/gif,image/webp"
ACCEPT_FILE = ",".join("." + e for e in FILE_MIME)


def file_max():
    return config.UPLOAD_MAX_MB * 1024 * 1024


def _dir():
    return os.path.join(os.path.dirname(os.path.abspath(db.DB_PATH)), "uploads")


def _path(token):
    if not re.fullmatch(r"[0-9a-f]{32}", token or ""):
        raise ValueError("bad token")
    return os.path.join(_dir(), token)


def _sniff(data):
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data[:3] == b"\xff\xd8\xff":
        return "jpg"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    if data.startswith(b"%PDF-"):
        return "pdf"
    if data.startswith(b"PK\x03\x04"):
        return "zip"
    if data.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"):
        return "ole"
    if b"\x00" not in data[:65536]:
        try:
            data.decode("utf-8")
            return "text"
        except UnicodeDecodeError:
            return None
    return None


def clean_name(name):
    """Brauzer bergan nom: yo'l, boshqaruv belgilari va xavfli belgilar olib tashlanadi."""
    name = unicodedata.normalize("NFC", (name or "").replace("\\", "/").split("/")[-1])
    name = "".join(ch for ch in name if unicodedata.category(ch)[0] != "C" and ch not in '<>:"|?*;')
    name = name.strip(" .") or "file"
    if len(name) > 120:
        stem, dot, ext = name.rpartition(".")
        name = (stem[:110] + "." + ext[:8]) if dot else name[:120]
    return name


def check(upload, image):
    """Faylni tekshiradi. (kengaytma, mime) yoki (None, xato kaliti)."""
    data = upload.data
    name = clean_name(upload.filename)
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if not data:
        return None, "file.err_empty"
    allowed = IMAGE_MIME if image else FILE_MIME
    if ext not in allowed:
        return None, "file.err_image" if image else "file.err_type"
    if _sniff(data) != _EXPECT[ext]:
        return None, "file.err_content"
    if len(data) > (IMAGE_MAX if image else file_max()):
        return None, "file.err_size"
    return (ext, allowed[ext]), None


def validate_form(req, image_field="image", files_field="files", allow_files=True):
    """Formadagi rasm va fayllarni oldindan tekshiradi (bazaga yozishdan oldin).
    -> (reja, xato matni kaliti). reja = [(upload, kind, (ext, mime)), ...]"""
    plan = []
    imgs = req.files.get(image_field, [])
    if len(imgs) > 1:
        return [], "file.err_count"
    for up in imgs:
        info, err = check(up, True)
        if err:
            return [], err
        plan.append((up, "image", info))
    if allow_files:
        fl = req.files.get(files_field, [])
        if len(fl) > MAX_FILES:
            return [], "file.err_count"
        for up in fl:
            info, err = check(up, False)
            if err:
                return [], err
            plan.append((up, "file", info))
    return plan, None


def save(upload, kind, info, entity, entity_id, user_id):
    ext, mime = info
    token = secrets.token_hex(16)
    os.makedirs(_dir(), mode=0o700, exist_ok=True)
    fd = os.open(_path(token), os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600)
    with os.fdopen(fd, "wb") as fh:
        fh.write(upload.data)
    name = clean_name(upload.filename)
    db.ex("""INSERT INTO attachments(token, entity, entity_id, kind, filename, mime, size, sha256, uploader_id, created_at)
             VALUES (?,?,?,?,?,?,?,?,?,?)""",
          (token, entity, entity_id, kind, name, mime, len(upload.data), hashlib.sha256(upload.data).hexdigest(), user_id, db.now()))
    db.audit(user_id, "Attachment", entity_id, None, {"entity": entity, "kind": kind, "filename": name, "size": len(upload.data)})
    return token


def save_avatar(upload, info, old_token=""):
    """Xodim avatari: fayl diskka yoziladi (attachments jadvaliga emas), token qaytadi. Eski avatar o'chiriladi."""
    token = secrets.token_hex(16)
    os.makedirs(_dir(), mode=0o700, exist_ok=True)
    fd = os.open(_path(token), os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600)
    with os.fdopen(fd, "wb") as fh:
        fh.write(upload.data)
    if old_token:
        remove_file(old_token)
    return token


def avatar_ok(token):
    """Avatar fayli diskda bormi (yo'q bo'lsa buzilgan rasm o'rniga bosh harflar ko'rsatiladi)."""
    try:
        return bool(token) and os.path.isfile(_path(token))
    except (OSError, ValueError):
        return False


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def remove_file(token):
    try:
        os.remove(_path(token))
    except (OSError, ValueError):
        pass


def image_mime(data):
    return IMAGE_MIME.get(_sniff(data) or "", "application/octet-stream")


def apply(plan, entity, entity_id, user_id):
    """Tekshirilgan rejani saqlaydi. Yangi rasm eskisining o'rnini egallaydi."""
    for up, kind, info in plan:
        if kind == "image":
            for old in listing(entity, entity_id, "image"):
                delete(old["token"])
        save(up, kind, info, entity, entity_id, user_id)


def listing(entity, entity_id, kind=None):
    sql = "SELECT * FROM attachments WHERE entity=? AND entity_id=?" + (" AND kind=?" if kind else "") + " ORDER BY id"
    return db.q(sql, (entity, entity_id, kind) if kind else (entity, entity_id))


def image(entity, entity_id):
    rows = listing(entity, entity_id, "image")
    return rows[-1] if rows else None


def counts(entity, ids):
    """{id: (rasm bormi, fayllar soni)} - ro'yxatlar uchun bitta so'rov."""
    ids = [int(i) for i in ids]
    if not ids:
        return {}
    out = {}
    for r in db.q(f"""SELECT entity_id, kind, COUNT(*) n, MAX(CASE WHEN kind='image' THEN token END) tok FROM attachments
                      WHERE entity=? AND entity_id IN ({",".join(str(i) for i in ids)}) GROUP BY entity_id, kind""", (entity,)):
        img, n = out.get(r["entity_id"], (None, 0))
        if r["kind"] == "image":
            img = r["tok"]
        else:
            n = r["n"]
        out[r["entity_id"]] = (img, n)
    return out


def delete(token):
    try:
        os.remove(_path(token))
    except (OSError, ValueError):
        pass
    db.ex("DELETE FROM attachments WHERE token=?", (token,))


def delete_for(entity, entity_id):
    for a in listing(entity, entity_id):
        delete(a["token"])


def read(token):
    with open(_path(token), "rb") as fh:
        return fh.read()


def human_size(n):
    for unit in ("B", "KB", "MB"):
        if n < 1024 or unit == "MB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
