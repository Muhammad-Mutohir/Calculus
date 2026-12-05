"""Bo'lim tizimlari: portal (bitta joydan ochish) va bir marta kirish (SSO)."""
import re
from urllib.parse import urlencode

from . import db, perms, sso, ui
from .i18n import t
from .perms import require
from .web import HTTPError, Redirect, dept_url, esc, link, route

STATUSES = ("external", "migrating", "internal")


def visible_apps(u, dept_id=None):
    rows = db.q("""SELECT a.*, d.name dname, d.color, d.subdomain FROM dept_apps a JOIN departments d ON d.id=a.department_id
                   WHERE (a.is_active=1 OR ?) ORDER BY d.name, a.name""", (1 if perms.is_admin(u) else 0,))
    rows = [a for a in rows if perms.can_open_app(u, a)]
    if dept_id is not None:
        rows = [a for a in rows if a["department_id"] == dept_id]
    return rows


def app_tiles(req, apps):
    if not apps:
        return ui.empty(req, "apps.none")
    out = []
    for a in apps:
        if a["migration_status"] == "internal" or not a["url"]:
            host = f'{a["subdomain"]}.{db.setting("base_domain", "")}'
        else:
            host = re.sub(r"^https?://", "", a["url"]).rstrip("/")
        logo = f'<img src="/static/logos/{esc(a["logo"])}" alt="">' if a["logo"] else f'<b>{esc(a["name"][:1])}</b>'
        sso_b = f'<span class="badge st-active">{esc(t(req, "apps.sso_on"))}</span>' if a["sso_enabled"] and a["migration_status"] != "internal" else ""
        target = ' target="_blank" rel="noopener"' if a["migration_status"] != "internal" else ""
        out.append(
            f'<div class="app{"" if a["migration_status"] == "internal" else " ext"}" style="--c:{esc(a["color"])}"><div class="al">{logo}</div><div class="am">'
            f'<b>{esc(a["name"])}</b> {ui.status_badge(req, "apps", a["migration_status"])} {sso_b}'
            f'<code>{esc(host)}</code><p>{esc(a["description"])}</p>{ui.dept_chip({"name": a["dname"], "color": a["color"]})}</div>'
            f'<a class="btn"{target} href="{esc(link(req, "/apps/%d/open" % a["id"]))}">{esc(t(req, "apps.open"))}{" ↗" if target else ""}</a></div>')
    return f'<div class="apps">{"".join(out)}</div>'


@route("/apps")
def apps_page(req):
    u = req.user
    apps = visible_apps(u, req.dept_ctx["id"] if req.dept_ctx else None)
    intro = ""
    act = f'<a class="btn ghost" href="/admin/apps">{esc(t(req, "apps.manage"))}</a>' if perms.is_admin(u) else ""
    return ui.layout(req, t(req, "nav.apps"), intro + app_tiles(req, apps), act)


@route(r"/apps/(?P<aid>\d+)/open")
def app_open(req, aid):
    u = req.user
    a = db.q1("SELECT * FROM dept_apps WHERE id=?", (int(aid),))
    if not a:
        raise HTTPError(404)
    require(perms.can_open_app(u, a))
    d = db.q1("SELECT * FROM departments WHERE id=?", (a["department_id"],))
    if a["migration_status"] == "internal" or not a["url"]:
        db.audit(u["id"], "AppOpen", a["id"], None, {"app": a["code"], "internal": True})
        raise Redirect(dept_url(req, d))
    base = a["url"].rstrip("/")
    if not a["sso_enabled"]:
        db.audit(u["id"], "AppOpen", a["id"], None, {"app": a["code"], "sso": False})
        raise Redirect(base + "/")
    claims = {"aud": a["code"], "sub": u["email"], "uid": u["id"], "name": u["full_name"], "role": u["role"],
              "dept": d["code"], "dept_role": perms.app_dept_role(u, a["department_id"]), "lang": u["lang"]}
    token = sso.make_token(a["sso_secret"], claims)
    db.audit(u["id"], "AppOpen", a["id"], None, {"app": a["code"], "sso": True, "dept_role": claims["dept_role"]})
    nxt = req.query.get("next", "")
    q = {"token": token}
    if nxt.startswith("/") and not nxt.startswith("//"):
        q["next"] = nxt
    raise Redirect(base + a["sso_path"] + "?" + urlencode(q))


# ---------------- Admin: tizimlarni boshqarish ----------------
@route("/admin/apps")
def admin_apps(req):
    require(perms.is_admin(req.user))
    rows = db.q("SELECT a.*, d.name dname, d.color FROM dept_apps a JOIN departments d ON d.id=a.department_id ORDER BY d.name")
    tbl = ui.table([t(req, "common.name"), t(req, "common.department"), "URL", t(req, "apps.migration"), "SSO", t(req, "common.status"), ""],
                   [[f'<b>{esc(a["name"])}</b> <code>{esc(a["code"])}</code>', ui.dept_chip({"name": a["dname"], "color": a["color"]}),
                     f'<code>{esc(a["url"])}</code>', ui.status_badge(req, "apps", a["migration_status"]),
                     "✓" if a["sso_enabled"] else "—", esc(t(req, "common.active" if a["is_active"] else "common.inactive")),
                     f'<a class="btn sm ghost" href="/admin/apps/{a["id"]}/edit">{esc(t(req, "common.edit"))}</a>'] for a in rows])
    act = f'<a class="btn" href="/admin/apps/new">+ {esc(t(req, "apps.new"))}</a>'
    guide = f'<p class="lead">{esc(t(req, "apps.admin_intro"))}</p>'
    return ui.layout(req, t(req, "apps.manage"), guide + ui.card("", tbl or ui.empty(req)), act)


@route("/admin/apps/new", methods=("GET", "POST"))
@route(r"/admin/apps/(?P<aid>\d+)/edit", methods=("GET", "POST"))
def admin_app_edit(req, aid=None):
    require(perms.is_admin(req.user))
    a = db.row_dict(db.q1("SELECT * FROM dept_apps WHERE id=?", (aid,))) if aid else None
    if aid and not a:
        raise HTTPError(404)
    err = ""
    if req.method == "POST":
        data = {"department_id": req.fi("department"), "code": req.f("code").lower(), "name": req.f("name"),
                "url": req.f("url").rstrip("/"), "sso_path": req.f("sso_path") or "/sso",
                "sso_enabled": 1 if req.form.get("sso_enabled") else 0, "description": req.f("description"),
                "logo": req.f("logo") or None, "migration_status": req.f("migration_status"),
                "is_active": 1 if req.form.get("is_active") else 0}
        from .views_core import _logo_choices as _lc
        if data["logo"] and data["logo"] not in _lc():
            data["logo"] = None
        if (not data["name"] or not data["department_id"] or not re.fullmatch(r"[a-z0-9_-]{2,40}", data["code"])
                or (data["migration_status"] != "internal" and not re.fullmatch(r"https?://[^\s/]+(/[^\s]*)?", data["url"]))
                or not data["sso_path"].startswith("/")
                or data["migration_status"] not in STATUSES):
            err = t(req, "err.invalid")
        elif db.q1("SELECT id FROM dept_apps WHERE code=? AND id!=?", (data["code"], aid or 0)):
            err = t(req, "dept.err_taken")
        else:
            regen = bool(req.form.get("regen"))
            if a:
                secret = sso.new_secret() if regen else a["sso_secret"]
                db.ex("""UPDATE dept_apps SET department_id=?, code=?, name=?, url=?, sso_path=?, sso_enabled=?, description=?, logo=?,
                         migration_status=?, is_active=?, sso_secret=? WHERE id=?""", (*data.values(), secret, a["id"]))
                db.audit(req.user["id"], "DeptApp", a["id"], {k: a[k] for k in data}, {**data, "secret_regenerated": regen})
                aid = a["id"]
            else:
                aid = db.ex("""INSERT INTO dept_apps(department_id, code, name, url, sso_path, sso_enabled, description, logo,
                               migration_status, is_active, sso_secret, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                            (*data.values(), sso.new_secret(), db.now()))
                db.audit(req.user["id"], "DeptApp", aid, None, data)
            raise Redirect(f"/admin/apps/{aid}/edit?ok=common.saved")
        a = {**(a or {}), **data}
    a = a or {"department_id": None, "code": "", "name": "", "url": "", "sso_path": "/sso", "sso_enabled": 1,
              "description": "", "logo": "", "migration_status": "external", "is_active": 1}
    from .views_core import _logo_choices
    depts = db.q("SELECT * FROM departments ORDER BY name")
    secret_box = ""
    if aid and a.get("sso_secret"):
        secret_box = (f'<div class="secret"><b>{esc(t(req, "apps.secret"))}</b><code>{esc(a["sso_secret"])}</code>'
                      f'<em>{esc(t(req, "apps.secret_hint"))}</em>'
                      f'<label class="chk"><input type="checkbox" name="regen" value="1"> {esc(t(req, "apps.regen"))}</label></div>')
    form = f"""<form method="post" class="card form">{ui.csrf_input(req)}
{f'<div class="flash err">{esc(err)}</div>' if err else ''}
<div class="g2">
{ui.field(t(req, "common.name"), f'<input name="name" required value="{esc(a["name"])}" placeholder="Falco OS">')}
{ui.field(t(req, "dept.code"), f'<input name="code" required pattern="[a-z0-9_-]{{2,40}}" value="{esc(a["code"])}" placeholder="falco-os">', t(req, "apps.code_hint"))}
{ui.field(t(req, "common.department"), f'<select name="department" required>{ui.options(depts, a["department_id"], empty="—")}</select>')}
{ui.field("URL", f'<input name="url" value="{esc(a["url"])}" placeholder="https://os.falco.uz">', t(req, "apps.url_hint"))}
{ui.field(t(req, "apps.sso_path"), f'<input name="sso_path" value="{esc(a["sso_path"])}">', t(req, "apps.sso_path_hint"))}
{ui.field(t(req, "apps.migration"), f'<select name="migration_status">{ui.opt_list([(s, t(req, "apps." + s)) for s in STATUSES], a["migration_status"])}</select>')}
{ui.field(t(req, "dept.logo"), f'<select name="logo">{ui.opt_list([("", "—")] + [(f, f) for f in _logo_choices()], a["logo"])}</select>')}
<div>
{ui.field(t(req, "apps.sso_on"), f'<input type="checkbox" name="sso_enabled" value="1" {"checked" if a["sso_enabled"] else ""}>')}
{ui.field(t(req, "common.active"), f'<input type="checkbox" name="is_active" value="1" {"checked" if a["is_active"] else ""}>')}
</div>
</div>
{ui.field(t(req, "common.description"), f'<textarea name="description" rows="2">{esc(a["description"])}</textarea>')}
{secret_box}
<button class="btn">{esc(t(req, "common.save"))}</button></form>"""
    return ui.layout(req, a["name"] or t(req, "apps.new"), form)
