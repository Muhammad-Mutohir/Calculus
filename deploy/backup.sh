#!/usr/bin/env bash
# Kunlik zaxira nusxa: bazaning xavfsiz nusxasi, oxirgi 30 kun saqlanadi.
set -e
# Zaxira nusxalarda parol xeshlari va moliyaviy ma'lumotlar bor: faqat root o'qiy olsin.
umask 077
SRC=/var/www/m-os/data/mos.sqlite3
DST=/var/backups/m-os
mkdir -p $DST
chown root:root $DST
chmod 700 $DST
sqlite3 $SRC ".backup '$DST/mos-$(date +%F).sqlite3'"
find $DST -name 'mos-*.sqlite3' -mtime +30 -delete
# Yuklangan fayllar (rasm, hujjatlar)
if [ -d /var/www/m-os/data/uploads ]; then
  tar -czf "$DST/uploads-$(date +%F).tar.gz" -C /var/www/m-os/data uploads
  find $DST -name 'uploads-*.tar.gz' -mtime +30 -delete
fi
# Avvalgi (eski skript yaratgan) nusxalarni ham yopamiz
chmod 600 $DST/* 2>/dev/null || true
