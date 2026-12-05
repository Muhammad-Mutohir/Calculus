# MOS boti (MOS 2.0)

Bot uchta ish qiladi: har bir kirishni himoya qiladi, kunni ochadi va hafta oxirida xodimlarni e'tirof etadi.

## Kirish qanday ishlaydi

1. Xodim emaili va parolini kiritadi. Keyinchalik bu qadam Cloudflare Access email kodi bilan almashtiriladi.
2. Qurilma ishonchli bo'lsa (oxirgi 7 kun ichida tasdiqlangan bo'lsa), xodim darhol kiradi.
3. Aks holda saytda 2 xonali raqam ko'rinadi. Botga esa 3 ta raqamli tugma va "Men emasman" tugmasi keladi. Xodim saytdagi raqamni tanlaydi. So'rov 2 daqiqa amal qiladi.
4. "Men emasman" bosilsa: so'rov bloklanadi, o'sha qurilma bekor qilinadi, asoschi va rahbariyatga (executive) ogohlantirish boradi. Bu holat parol boshqa odamga ma'lum bo'lganini bildiradi.

Sozlama `device_approval`:
- `off`: tasdiqlash yo'q.
- `linked`: Telegram'i ulangan xodimlar uchun majburiy (o'tish davri).
- `required`: hamma uchun majburiy. Telegram'i ulanmagan xodim tizimga kira olmaydi.

## Ulash

- **Admin:** Xodimlar → xodim → Tahrirlash → **Taklif havolasi**. Havola 24 soat amal qiladi va bir martalik. Uni xodimga shaxsan yuboring.
- **Xodimning o'zi:** Profil → **Telegram'ni ulash**. Havola 10 daqiqa amal qiladi.

Telefon yo'qolsa: COO xodimni shaxsan tekshiradi, keyin admin **Telegram'ni uzish** yoki **Hamma joydan chiqarish** tugmasini bosadi va yangi taklif havolasini beradi.

## Xabarlar

- **Ertalab** (ish kunlari, 08:30): "Xayrli tong", kun hikmati (Forobiy kutubxonasidan, tartib bilan) va bugungi vazifalar soni.
- **Juma** (18:00): "Hafta yakuni", muddatida yopilgan vazifalar soni, "Hafta ustasi" (agar tanlangan bo'lsa) va 11-qator.
- **"Hafta ustasi"** bo'limi rahbari, rahbariyat yoki admin tomonidan /recognition sahifasida juma soat 16:00 gacha tanlanadi.
- **Buyruqlar:** `/bugun` (bugungi vazifalar), `/yordam` (kimga murojaat qilish). Bot faqat ulangan xodimlarga javob beradi.

## Xavfsizlik

- Chat ID qo'lda yozilmaydi: ulash faqat bir martalik havola orqali bo'ladi. Faqat shaxsiy chat ulanadi. Bitta Telegram faqat bitta xodimga ulanadi.
- Tasdiqlash tugmasi faqat so'rov egasining chatidan qabul qilinadi.
- Bot long polling orqali ishlaydi, ochiq webhook manzili yo'q. Shuning uchun sayt Cloudflare Access orqasiga yashirilganda ham bot ishlayveradi.
- Bot tokeni audit jurnaliga yozilmaydi va Sozlamalar sahifasida ko'rinmaydi.
- Bot xabarlarida emoji va undov belgisi ishlatilmaydi, xodimga "siz" deb murojaat qilinadi.
