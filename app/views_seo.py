"""Xizmat fayllari: robots.txt, sitemap.xml, security.txt, favicon, PWA manifest.

MOS 2.0: ochiq yuz yo'q - hech bir sahifa indekslanmaydi (kirish sahifasi ham), sitemap bo'sh."""
from datetime import timedelta

from . import config, db
from .i18n import LANGS
from .web import Response, esc, route, serve_static, site_url

_CACHE = [("Cache-Control", "public, max-age=3600")]


def _public_paths():
    return []          # MOS 2.0: qidiruv tizimlari uchun ochiq sahifa yo'q


@route("/robots.txt", login=False)
def robots(req):
    body = "User-agent: *\nDisallow: /\n"
    return Response(body, content_type="text/plain; charset=utf-8", headers=_CACHE)


@route("/sitemap.xml", login=False)
def sitemap(req):
    site = site_url(req)
    urls = []
    for p in _public_paths():
        alts = "".join(f'<xhtml:link rel="alternate" hreflang="{k}" href="{esc(site + p + ("" if k == "uz" else "?lang=" + k))}"/>'
                       for k in LANGS)
        urls.append(f"<url><loc>{esc(site + p)}</loc>{alts}<changefreq>monthly</changefreq>"
                    f"<priority>{'1.0' if p == '/login' else '0.8'}</priority></url>")
    body = ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:xhtml="http://www.w3.org/1999/xhtml">'
            + "".join(urls) + "</urlset>")
    return Response(body, content_type="application/xml; charset=utf-8", headers=_CACHE)


@route("/.well-known/security.txt", login=False)
def security_txt(req):
    contact = config.SECURITY_CONTACT or "mailto:admin@" + (db.setting("base_domain", "") or "localhost")
    expires = (db.local_now() + timedelta(days=365)).strftime("%Y-%m-%dT00:00:00.000Z")
    body = (f"Contact: {contact}\nExpires: {expires}\nPreferred-Languages: uz, ru, en\n"
            f"Canonical: {site_url(req)}/.well-known/security.txt\n")
    return Response(body, content_type="text/plain; charset=utf-8", headers=_CACHE)


@route("/favicon.ico", login=False)
def favicon(req):
    return serve_static("/static/brand/mos-icon-64.png")


@route("/manifest.webmanifest", login=False)
def manifest(req):
    """Telefonda "Bosh ekranga qo'shish" uchun: MOS belgisi va nomi, alohida oyna sifatida ochiladi."""
    import json
    body = json.dumps({
        "name": "MOS", "short_name": "MOS", "start_url": "/", "scope": "/", "display": "standalone",
        "background_color": "#18181b", "theme_color": "#0061fe", "lang": "uz",
        "icons": [{"src": "/static/brand/mos-icon-192.png", "sizes": "192x192", "type": "image/png"},
                  {"src": "/static/brand/mos-icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any maskable"}],
    }, ensure_ascii=False)
    return Response(body, content_type="application/manifest+json; charset=utf-8", headers=_CACHE)
