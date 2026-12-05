#!/usr/bin/env bash
# Serverda ishga tushiriladi:  sudo bash /var/www/m-os/deploy/setup.sh mcompany.uz [PORT]
# Boshqa saytlar ishlab turgan (umumiy) serverda ham xavfsiz: boshqa nginx saytlariga, default saytga
# va boshqa portlarga tegmaydi. Qayta ishga tushirsa bo'ladi (masalan DNS tayyor bo'lgach SSL uchun).
set -e
DOMAIN="${1:-mcompany.uz}"
PORT="${2:-8010}"
APP=/var/www/m-os
SUBS="os tech media marketing sales finance operations hr culture academy falco office"

# 0) Port bo'shmi? (o'zimizning m-os xizmati band qilgan bo'lsa - qayta o'rnatish, muammo emas)
if ss -ltn "( sport = :$PORT )" | grep -q ":$PORT" && ! systemctl is-active --quiet m-os; then
  echo "XATO: $PORT-port boshqa dastur tomonidan band. Boshqa port bering, masalan:"
  echo "  sudo bash $APP/deploy/setup.sh $DOMAIN 8095"
  exit 1
fi

# 1) Paketlar (o'rnatilganlari yangilanmaydi)
apt-get install -y --no-upgrade python3 nginx certbot python3-certbot-nginx sqlite3

mkdir -p $APP/data

# 2) .env - faqat birinchi marta yaratiladi (keyin qo'lda tahrirlanadi)
if [ ! -f $APP/.env ]; then
  SECRET=$(python3 -c "import secrets; print(secrets.token_urlsafe(48))")
  sed -e "s|^MOS_SECRET_KEY=.*|MOS_SECRET_KEY=$SECRET|" \
      -e "s|^MOS_TRUST_PROXY=.*|MOS_TRUST_PROXY=1|" \
      -e "s|^MOS_ALLOWED_HOSTS=.*|MOS_ALLOWED_HOSTS=.$DOMAIN|" \
      -e "s|^MOS_SITE_URL=.*|MOS_SITE_URL=https://os.$DOMAIN|" \
      -e "s|^MOS_SECURITY_CONTACT=.*|MOS_SECURITY_CONTACT=mailto:admin@$DOMAIN|" \
      -e "s|^MOS_DEMO=.*|MOS_DEMO=0|" \
      $APP/.env.example > $APP/.env
  echo ".env yaratildi: $APP/.env"
fi

chown -R www-data:www-data $APP
chmod 600 $APP/.env
chmod 700 $APP/data

# 3) nginx: faqat o'zimizning sayt (boshqa saytlar va default saytga tegilmaydi)
sed -e "s/mcompany\.uz/$DOMAIN/g" -e "s/127\.0\.0\.1:8010/127.0.0.1:$PORT/g" $APP/deploy/nginx-m-os.conf > /etc/nginx/sites-available/m-os
ln -sf /etc/nginx/sites-available/m-os /etc/nginx/sites-enabled/m-os
if ! nginx -t; then
  rm -f /etc/nginx/sites-enabled/m-os
  echo "XATO: nginx sozlamasi tekshiruvdan o'tmadi. m-os sayti o'chirildi, boshqa saytlar o'zgarmadi."
  exit 1
fi
systemctl reload nginx

# 4) Ilova xizmati
sed "s/--port 8010/--port $PORT/" $APP/deploy/m-os.service > /etc/systemd/system/m-os.service
systemctl daemon-reload
systemctl enable m-os
systemctl restart m-os
sleep 3

# 5) Server sozlamalari (subdomenlar, cookie)
DB=$APP/data/mos.sqlite3
sqlite3 $DB "UPDATE settings SET value='$DOMAIN' WHERE key='base_domain';
UPDATE settings SET value='os.$DOMAIN' WHERE key='main_host';
UPDATE settings SET value='1' WHERE key='use_subdomains';
UPDATE settings SET value='.$DOMAIN' WHERE key='cookie_domain';"

# 6) HTTPS (SSL) - faqat bizning subdomenlar uchun alohida sertifikat
ARGS=""
for s in $SUBS; do ARGS="$ARGS -d $s.$DOMAIN"; done
if certbot --nginx --cert-name m-os $ARGS --non-interactive --agree-tos -m admin@$DOMAIN --redirect; then
  sqlite3 $DB "UPDATE settings SET value='1' WHERE key='secure_cookies';"
  echo "SSL o'rnatildi."
else
  echo "SSL o'rnatilmadi: DNS yozuvlari tayyor bo'lgach skriptni qayta ishga tushiring."
fi
chown -R www-data:www-data $APP/data
systemctl restart m-os

# 7) Kunlik zaxira nusxa (har kuni soat 03:30)
chmod +x $APP/deploy/backup.sh
echo "30 3 * * * root $APP/deploy/backup.sh" > /etc/cron.d/m-os-backup
chmod 600 $APP/data/mos.sqlite3 || true

# Toza baza: demo foydalanuvchilar yo'q (MOS_DEMO=0). Birinchi administrator:
echo ""
echo "Administrator yarating:"
echo "  cd $APP && sudo -u www-data python3 run.py createadmin admin@$DOMAIN \"Ism Familiya\""
echo "Tayyor: https://os.$DOMAIN  (ilova porti: $PORT)"
