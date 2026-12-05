"""Fayllarni berish va o'chirish. Har so'rovda fayl tegishli yozuvni (loyiha, karta, belgi) ko'rish huquqi tekshiriladi."""
from urllib.parse import quote

from . import db, files, perms, ui
from .i18n import t
from .web import HTTPError, Redirect, Response, esc, link, route


def _entity(a):
    if a["entity"] == "column":
        return db.q1("SELECT b.* FROM board_columns c JOIN boards b ON b.id=c.board_id WHERE c.id=?", (a["entity_id"],))
    if a["entity"] == "board":
        return db.q1("SELECT * FROM boards WHERE id=?", (a["entity_id"],))
    if a["entity"] == "task":
        return db.q1("SELECT * FROM tasks WHERE id=?", (a["entity_id"],))
    return db.q1("SELECT * FROM calendar_events WHERE id=?", (a["entity_id"],))


def can_view(u, a, e):
    if a["entity"] in ("board", "column"):
        return perms.can_view_board(u, e)
    if a["entity"] == "task":
        return perms.can_view_task(u, e)
    return perms.can_view_event(u, e)


def can_edit(u, a, e):
    if a["entity"] in ("board", "column"):
        return perms.can_manage_board(u, e)
    if a["entity"] == "task":
        return perms.can_edit_task(u, e)
    return perms.can_edit_event(u, e)


def back_url(a):
    if a["entity"] == "column":
        c = db.q1("SELECT board_id FROM board_columns WHERE id=?", (a["entity_id"],))
        return "/boards/%d" % (c["board_id"] if c else 0)
    return {"board": "/boards/%d/edit", "task": "/tasks/%d", "event": "/calendar/%d"}[a["entity"]] % a["entity_id"]


def _load(req, token):
    a = db.q1("SELECT * FROM attachments WHERE token=?", (token,))
    e = _entity(a) if a else None
    # Ruxsat yo'q bo'lsa ham 404: fayl borligi oshkor qilinmaydi
    if not a or not e or not can_view(req.user, a, e):
        raise HTTPError(404)
    return a, e


@route(r"/files/(?P<token>[0-9a-f]{32})")
def file_get(req, token):
    a, _ = _load(req, token)
    try:
        data = files.read(token)
    except OSError:
        raise HTTPError(404)
    inline = a["kind"] == "image" and a["mime"].startswith("image/") and req.query.get("download") != "1"
    ascii_name = "".join(ch if 32 <= ord(ch) < 127 and ch not in '"\\' else "_" for ch in a["filename"])
    disp = f'{"inline" if inline else "attachment"}; filename="{ascii_name}"; filename*=UTF-8\'\'{quote(a["filename"])}'
    return Response(data, content_type=a["mime"], headers=[
        ("Content-Disposition", disp), ("Cache-Control", "private, max-age=3600"),
        # Fayl sahifa sifatida ochilsa ham hech narsa bajarilmaydi
        ("Content-Security-Policy", "default-src 'none'; img-src 'self'; style-src 'unsafe-inline'; sandbox"),
    ])


@route(r"/users/(?P<uid>\d+)/avatar")
def user_avatar(req, uid):
    """Xodim avatari: uni ko'ra oladiganlarga (perms.can_view_user). Asoschi va rahbariyat (rank I-III) rasmi
    Messenger'da hammaga ko'rsatiladi, shuning uchun ularniki tizimga kirgan har bir xodimga ochiq."""
    x = db.q1("SELECT * FROM users WHERE id=?", (int(uid),))
    if not x or not x["avatar"] or not req.user:
        raise HTTPError(404)
    from . import perms_v2
    public = bool(x["is_active"])          # Inner Circle: faol a'zoning rasmi hammaga ko'rinadi
    if not public and not perms.can_view_user(req.user, x["id"]):
        raise HTTPError(404)
    try:
        data = files.read(x["avatar"])
    except (OSError, ValueError):
        raise HTTPError(404)
    return Response(data, content_type=files.image_mime(data), headers=[
        ("Cache-Control", "private, max-age=3600"), ("Content-Disposition", "inline"),
        ("Content-Security-Policy", "default-src 'none'; sandbox")])


@route(r"/users/(?P<uid>\d+)/passport")
def user_passport_file(req, uid):
    """Pasport skani: faqat maxfiy ma'lumotni ko'ra oladiganlarga (perms.can_view_private). Har ochilish auditga yoziladi."""
    x = db.q1("SELECT * FROM users WHERE id=?", (int(uid),))
    if not x or not x["passport_file"] or not req.user or not perms.can_view_private(req.user, x["id"]):
        raise HTTPError(404)
    try:
        data = files.read(x["passport_file"])
    except (OSError, ValueError):
        raise HTTPError(404)
    db.audit(req.user["id"], "User", x["id"], None, {"event": "passport_file_viewed"})
    mime = x["passport_file_mime"] or "application/octet-stream"
    ext = {"application/pdf": "pdf", "image/png": "png", "image/jpeg": "jpg", "image/webp": "webp"}.get(mime, "bin")
    return Response(data, content_type=mime, headers=[
        ("Content-Disposition", f'inline; filename="passport-{x["id"]}.{ext}"'), ("Cache-Control", "private, no-store"),
        ("Content-Security-Policy", "default-src 'none'; img-src 'self'; style-src 'unsafe-inline'; object-src 'self'; plugin-types application/pdf; sandbox")])


@route(r"/ventures/(?P<vid>\d+)/logo")
def venture_logo(req, vid):
    """Venture uchun yuklangan logo (ommaviy ko'rinadi, bo'lim logosi kabi)."""
    v = db.q1("SELECT * FROM ventures WHERE id=?", (int(vid),))
    if not v or not v["logo_file"] or not req.user:
        raise HTTPError(404)
    try:
        data = files.read(v["logo_file"])
    except (OSError, ValueError):
        raise HTTPError(404)
    mime = v["logo_file_mime"] or "image/png"
    return Response(data, content_type=mime, headers=[
        ("Cache-Control", "private, max-age=300"),
        ("Content-Security-Policy", "default-src 'none'; img-src 'self'; sandbox")])


@route(r"/files/(?P<token>[0-9a-f]{32})/delete", methods=("POST",))
def file_delete(req, token):
    a, e = _load(req, token)
    if not can_edit(req.user, a, e):
        raise HTTPError(403)
    files.delete(token)
    db.audit(req.user["id"], "Attachment", a["entity_id"], {"entity": a["entity"], "filename": a["filename"]}, None)
    raise Redirect(link(req, back_url(a) + "?ok=common.deleted"))


@route(r"/files/(?P<token>[0-9a-f]{32})/edit", methods=("POST",))
def file_edit(req, token):
    """Rasm yoki faylni tahrirlash: nomini o'zgartirish va/yoki boshqa fayl bilan almashtirish (tur qoidalari o'sha)."""
    a, e = _load(req, token)
    if not can_edit(req.user, a, e):
        raise HTTPError(403)
    back = back_url(a)
    up = (req.files.get("file") or [None])[0]
    name = files.clean_name(req.f("name")) if req.f("name") else ""
    new = {}
    if up:
        info, err = files.check(up, a["kind"] == "image")
        if err:
            raise Redirect(link(req, back + "?err=" + err))
        new_token = files.save_avatar(up, info)          # diskka yangi token bilan yoziladi
        files.remove_file(a["token"])
        new = {"token": new_token, "mime": info[1], "size": len(up.data), "sha256": files.sha256(up.data),
               "filename": files.clean_name(up.filename)}
    if name:
        # Kengaytma saqlanadi: "hisobot" -> "hisobot.pdf" (tur nomdan emas, mazmundan aniqlanadi)
        ext = (new.get("filename") or a["filename"]).rsplit(".", 1)[-1]
        new["filename"] = name if name.lower().endswith("." + ext.lower()) else f"{name}.{ext}"
    if new:
        sets = ", ".join(f"{k}=?" for k in new)
        db.ex(f"UPDATE attachments SET {sets} WHERE id=?", (*new.values(), a["id"]))
        db.audit(req.user["id"], "Attachment", a["entity_id"], {"filename": a["filename"]},
                 {"filename": new.get("filename", a["filename"]), "replaced": bool(up)})
    raise Redirect(link(req, back + "?ok=common.saved"))


# =====================================================================
#  FORMA VA RO'YXAT UCHUN YORDAMCHILAR
# =====================================================================
def upload_fields(req, entity=None, entity_id=None, allow_files=True):
    """Rasm (+ fayllar) maydonlari. Tahrirlashda joriy rasm va "olib tashlash" belgisi."""
    cur = files.image(entity, entity_id) if entity_id else None
    preview = ""
    if cur:
        preview = (f'<div class="up-cur"><img src="/files/{esc(cur["token"])}" alt=""><label class="chk">'
                   f'<input type="checkbox" name="remove_image" value="1"> {esc(t(req, "file.remove_image"))}</label></div>')
    out = ui.field(t(req, "file.image"), f'{preview}<input type="file" name="image" accept="{files.ACCEPT_IMAGE}">',
                   t(req, "file.image_hint"))
    if allow_files:
        out += ui.field(t(req, "file.files"), f'<input type="file" name="files" multiple accept="{files.ACCEPT_FILE}">',
                        t(req, "file.files_hint", mb=files.file_max() // (1024 * 1024), n=files.MAX_FILES))
    return out


def attachments_html(req, entity, entity_id, editable):
    """Rasm va fayllar ro'yxati (yuklab olish, ruxsat bo'lsa - o'chirish)."""
    rows = files.listing(entity, entity_id)
    if not rows:
        return ""
    img = [a for a in rows if a["kind"] == "image"]
    out = ""
    if img:
        out += f'<a href="/files/{esc(img[-1]["token"])}" target="_blank" rel="noopener"><img class="att-img" src="/files/{esc(img[-1]["token"])}" alt=""></a>'
    items = []
    for a in rows:
        if a["kind"] == "image" and a is not img[-1]:
            continue
        rm = edit = ""
        if editable:
            accept = files.ACCEPT_IMAGE if a["kind"] == "image" else files.ACCEPT_FILE
            stem = a["filename"].rsplit(".", 1)[0]
            name_in = '<input name="name" maxlength="110" value="%s">' % esc(stem)
            file_in = '<input type="file" name="file" accept="%s">' % accept
            edit = (f'<details class="att-edit"><summary class="btn sm ghost" title="{esc(t(req, "common.edit"))}">✎ {esc(t(req, "common.edit"))}</summary>'
                    f'<form method="post" enctype="multipart/form-data" action="{esc(link(req, "/files/%s/edit" % a["token"]))}">{ui.csrf_input(req)}'
                    f'{ui.field(t(req, "file.rename"), name_in)}{ui.field(t(req, "file.replace"), file_in)}'
                    f'<button class="btn sm">{esc(t(req, "common.save"))}</button></form></details>')
            rm = (f'<form method="post" action="{esc(link(req, "/files/%s/delete" % a["token"]))}" '
                  f'data-confirm="{esc(t(req, "common.confirm_delete"))}">{ui.csrf_input(req)}'
                  f'<button class="btn sm ghost danger" aria-label="{esc(t(req, "common.delete"))}">×</button></form>')
        icon = "🖼" if a["kind"] == "image" else "📎"
        items.append(f'<li><a href="/files/{esc(a["token"])}?download=1">{icon} {esc(a["filename"])}</a>'
                     f'<small class="muted">{esc(files.human_size(a["size"]))}</small>{edit}{rm}</li>')
    return out + f'<ul class="att-list">{"".join(items)}</ul>'
