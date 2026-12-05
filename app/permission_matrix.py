"""Har bir ekranda har bir rol nimani ko'radi (ruxsatlar sahifasi va test hisobotida ishlatiladi)."""

MATRIX = [
    ("nav.dashboard", {"admin": "pm.dash.all", "executive": "pm.dash.all", "head": "pm.dash.head", "member": "pm.dash.member"}),
    ("nav.calendar", {"admin": "pm.cal.all", "executive": "pm.cal.all", "head": "pm.cal.head", "member": "pm.cal.view"}),
    ("ea.title", {"admin": "pm.ea.all", "executive": "pm.ea.all", "head": "pm.ea.head", "member": "pm.ea.own"}),
    ("nav.messenger", {"admin": "pm.fb.all", "executive": "pm.fb.all", "head": "pm.fb.head", "member": "pm.fb.member"}),
    ("nav.departments", {"admin": "pm.dept.all_edit", "executive": "pm.dept.all", "head": "pm.dept.own", "member": "pm.dept.own"}),
    ("nav.users", {"admin": "pm.users.all_edit", "executive": "pm.users.all", "head": "pm.users.head", "member": "pm.users.member"}),
    ("ppl.tab_activity", {"admin": "pm.act.all", "executive": "pm.act.all", "head": "pm.act.head", "member": "pm.no"}),
    ("nav.signups", {"admin": "pm.su.all", "executive": "pm.no", "head": "pm.su.head", "member": "pm.no"}),
    ("user.hourly_cost", {"admin": "pm.cost.all", "executive": "pm.cost.all", "head": "pm.cost.head", "member": "pm.cost.own"}),
    ("nav.requests", {"admin": "pm.req.all", "executive": "pm.req.exec", "head": "pm.req.head", "member": "pm.req.member"}),
    ("nav.tasks", {"admin": "pm.task.all", "executive": "pm.task.read", "head": "pm.task.head", "member": "pm.task.member"}),
    ("board.tab_boards", {"admin": "pm.board.all", "executive": "pm.board.all", "head": "pm.board.head", "member": "pm.board.member"}),
    ("nav.ventures", {"admin": "pm.ven.all", "executive": "pm.ven.all", "head": "pm.ven.head", "member": "pm.ven.member"}),
    ("nav.reports", {"admin": "pm.rep.all", "executive": "pm.rep.all", "head": "pm.rep.head", "member": "pm.rep.own"}),
    ("nav.admin", {"admin": "pm.admin.yes", "executive": "pm.no", "head": "pm.no", "member": "pm.no"}),
]
