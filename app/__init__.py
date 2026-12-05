"""MOS (M Operating System) - bo'limlar, xodimlar, loyihalar va bo'limlararo arizalar tizimi."""
from . import views_admin, views_apps, views_boards, views_calendar, views_core, views_files, views_messenger, views_register, views_seo, views_work  # noqa: F401  (marshrutlarni ro'yxatdan o'tkazadi)
from . import views_money, views_org, views_sales  # noqa: F401  (v2: daromad va tashkiliy tuzilma)
from . import views_tg  # noqa: F401  (MOS 2.0: Telegram'da tasdiqlash, xush kelibsiz, ulash)
from . import views_mos  # noqa: F401  (MOS 2.0: onboarding, Hafta ustasi)
from . import views_ledger  # noqa: F401  (Founder Time Ledger - faqat asoschi)
from . import views_bottlenecks  # noqa: F401  (Bottleneck sikli)
from . import views_people  # noqa: F401  (Inner Circle: ro'yxat, profil, Fozil rank)
from .views_core import error_page
from .web import make_app

application = make_app(error_page)
