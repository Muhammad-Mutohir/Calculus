"""Tarjimalar: Translation jadvalidan (key, uz, ru, en). Admin paneldan tahrirlanadi."""
from . import db
from .strings import DEFAULTS

LANGS = ("uz", "ru", "en")
LANG_NAMES = {"uz": "O'zbekcha", "ru": "Русский", "en": "English"}
_cache = {}


def reload():
    _cache.clear()
    for r in db.q("SELECT key, uz, ru, en FROM translations"):
        _cache[r["key"]] = {"uz": r["uz"], "ru": r["ru"], "en": r["en"]}


def sync_defaults():
    """Yangi kalitlarni qo'shadi va kodda o'zgargan matnlarni yangilaydi. Admin o'zgartirgan matnlarga (is_custom=1) tegmaydi."""
    conn = db.get()
    try:
        conn.executemany(
            """INSERT INTO translations(key, uz, ru, en) VALUES (?,?,?,?)
               ON CONFLICT(key) DO UPDATE SET uz=excluded.uz, ru=excluded.ru, en=excluded.en WHERE translations.is_custom=0""",
            [(k, v[0], v[1], v[2]) for k, v in DEFAULTS.items()],
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    reload()


def t(req_or_lang, key, **kw):
    lang = req_or_lang if isinstance(req_or_lang, str) else getattr(req_or_lang, "lang", "uz")
    if not _cache:
        reload()
    row = _cache.get(key)
    if row:
        text = row.get(lang) or row.get("uz") or key
    elif key in DEFAULTS:
        text = DEFAULTS[key][LANGS.index(lang)] if lang in LANGS else DEFAULTS[key][0]
    else:
        text = key
    if kw:
        try:
            text = text.format(**kw)
        except (KeyError, IndexError, ValueError):
            pass
    return text
