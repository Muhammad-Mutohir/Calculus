# M Company OS — Administrator uchun qo'llanma

**Kirish:** `https://os.mcompany.uz` (bo'limlar: `tech.`, `media.`, `marketing.`, `sales.`, `finance.`, `operations.`, `hr.`, `culture.`, `academy.`, `falco.`). Bir marta kirsangiz, barcha subdomenlarda kirgan holatda qolasiz.

## 1. Rollar
| Rol | Nimani ko'radi va qiladi |
|---|---|
| **Administrator** | Hamma narsa: bo'lim va xodim qo'shish, sozlamalar, tarjimalar, audit jurnali. |
| **Rahbariyat** | Butun kompaniyani o'qiydi (xarajatlar bilan), loyiha yaratadi, istalgan bo'lim nomidan ariza yuboradi. |
| **Bo'lim boshlig'i** | Faqat o'z bo'limi: a'zolar va ularning oylik maoshi, vazifalar, kelgan arizalarni qabul qilish yoki rad etish. |
| **Xodim** | O'z bo'limi (yoki 2 ta bo'limi), o'z vazifalari, arizalari va soatlari. Boshqalarning oylik maoshini **ko'rmaydi**. |

## 2. Yangi xodim qo'shish
**Xodimlar** sahifasida faqat ishchilar (bo'lim boshliqlari va xodimlar) turadi. Rahbariyat (CEO), asoschi va admin bu ro'yxatda ko'rinmaydi.

**Ro'yxatda nima bor:**
- **Har bir qator:** avatar, ism, kasbi va darajasi (Stajyor, Junior, Middle, Senior, Lead), bo'limlari, telefoni, **loyihalar** soni (ochiq vazifalari bor doska va loyihalar) va **holati**. "Band" — jarayondagi vazifasi bor; "Bo'sh" — yo'q.
- **Qidiruv va filtrlar:** qidiruv ism, email, telefon, kasb yoki Telegram bo'yicha. Filtrlar: bo'lim, daraja, holat.
- **⋮ menyu:** Profil, Tahrirlash, Nofaol qilish yoki Faollashtirish (faqat admin). Nofaol xodim tizimga kira olmaydi, tarixi saqlanadi. Ishdan ketgan xodimni o'chirmang, nofaol qiling.
- **Faollik tabi:** xodimlarning so'nggi harakatlari (vazifa, ariza, kalendar, loyiha). Uni rahbariyat ko'radi, boshliq esa faqat o'z bo'limiga tegishlisini. Anonim xabarlar va kirishlar bu yerda ko'rsatilmaydi.

**+ Xodim qo'shish** (faqat admin):
- **Majburiy maydonlar:** ism, familiya, email, parol va uning takrori, rol, asosiy bo'lim.
- **Ixtiyoriy maydonlar:**
  - kasbi va darajasi;
  - telefon (`+998XXXXXXXXX`) va Telegram (`@username`);
  - avatar (rasm, 5 MB gacha) va tug'ilgan sana;
  - manzil, 2-bo'lim, oylik maosh (soatlik narx undan avtomatik hisoblanadi: oylik ÷ `month_hours`, standart 176), oylik qachondan hisoblanishi (sana: undan oldingi soatlar xarajatga 0 bo'lib kiradi), "Oylik to'lanadi" belgisi (ikkinchi shaxsiy akkaunt uchun olib tashlanadi: maosh va xarajat hisoblanmaydi), til.
- **Boshliq roli:** rolni "Bo'lim boshlig'i" qilsangiz, u asosiy bo'limiga boshliq bo'ladi.

**Shaxsiy ma'lumotlar:** tug'ilgan sana va manzilni faqat xodimning o'zi, admin, rahbariyat va uning boshlig'i ko'radi; hamkasblar ko'rmaydi. Avatarni ham faqat xodimni ko'ra oladiganlar ochadi.

## 2a. Ro'yxatdan o'tish (xodim o'zi ariza beradi)
Xodim `https://os.mcompany.uz/register` sahifasini ochadi. U yerda F.I.Sh., email, telefon (ixtiyoriy), **bo'lim** va parolni kiritib ariza yuboradi. Ariza hali hisob emas: ariza egasi tasdiqlanmaguncha tizimga kira olmaydi.

1. Ariza haqida administratorlarga va tanlangan bo'lim boshlig'iga bildirishnoma boradi.
2. **Xodimlar → Yangi xodimlar arizalari** sahifasida ariza **tasdiqlanadi** yoki **rad etiladi**. Tasdiqlash huquqi administratorda va o'sha bo'lim boshlig'ida bor.
3. Ariza tasdiqlangach, xodim "Xodim" roli bilan yaratiladi va o'z email va paroli bilan kiradi. Oylik maosh, rol va 2-bo'limni keyin administrator **Xodimlar → Tahrirlash** sahifasida belgilaydi.

**Himoya qanday ishlaydi:**
- **Parol:** kamida 10 belgi, unda kichik harf, katta harf va raqam bo'lishi kerak. Oddiy parollar va ism yoki emailni o'z ichiga olgan parollar qabul qilinmaydi.
- **Botlardan himoya:** formani juda tez yuborgan yoki yashirin maydonni to'ldirgan botlar jimgina rad etiladi.
- **Chastota cheklovi:** bitta IP manzildan soatiga 5 tagacha ariza qabul qilinadi.
- **Email oshkor qilinmaydi:** band emailga ham, yangisiga ham bir xil javob beriladi, shuning uchun qaysi email tizimda borligini bilib bo'lmaydi.
- **Parol tozalanadi:** ariza ko'rib chiqilgach, uning parol xeshi arizadan o'chiriladi.

**Boshqarish:**
- Ro'yxatdan o'tishni vaqtincha yopish: **Sozlamalar** sahifasida `allow_registration` = `0`.
- Butunlay o'chirish: `.env` faylida `MOS_ALLOW_REGISTRATION=0`.
- Faqat korporativ emaillarni qabul qilish: `.env` faylida `MOS_REGISTRATION_DOMAINS=mcompany.uz`.

## 3. Yangi bo'lim qo'shish
**Bo'limlar → + Yangi bo'lim**: nom, kod, subdomen (masalan `design` → `design.mcompany.uz`), rang va logotip. Yangi subdomen ishlashi uchun serverda nginx va SSL'ga ham qo'shilishi kerak (README'dagi 4-qadam).

## 4. Arizalar qanday ishlaydi
1. Xodim **Arizalar → + Yangi ariza** orqali qaysi bo'limdan nima kerakligini yozadi. 2 ta bo'limi bo'lsa, qaysi biri nomidan so'rayotganini tanlaydi.
2. Qabul qiluvchi bo'lim boshlig'iga bildirishnoma boradi. Boshliq arizani **qabul qilib, ijrochi tayinlaydi** yoki sababini yozib **rad etadi**. Bo'limda boshliq bo'lmasa, bildirishnoma administratorga boradi.
3. Ijrochi "Ishni boshlash", so'ng "Bajarildi" tugmasini bosadi.
4. Arizachi natijani **tasdiqlab yopadi** yoki **qayta ochadi**.

Ariza qabul qilinganda o'sha bo'limda avtomatik vazifa ochiladi. Unga yozilgan soatlar arizadagi loyiha xarajatiga qo'shiladi.

## 4a. Vazifalar: loyihalar va doskalar
**Vazifalar** sahifasida loyihalar kartochka ko'rinishida turadi. Har bir kartochkada bajarilganlik foizi, bo'limlar, yaratilgan sana va muddat ko'rinadi.

- **+ Loyiha qo'shish:** nom, bo'limlar (dumaloq belgilar), muddat, rang va izoh kiritiladi. Loyihani admin, rahbariyat va bo'lim boshlig'i (o'z bo'limlari uchun) ochadi.
- **Doska:** loyihani ochsangiz, 8 ta standart ustun paydo bo'ladi: *Topshirildi, Qabul qilindi, Jarayonda, Bajarildi, Tekshiruvda, Tuzatishga qaytarildi, To'xtatildi, Tasdiqlandi*.
- **Karta qo'shish:** ustundagi **+ Karta qo'shish** orqali. Kartani doska bo'limlari xodimlari qo'shadi.
- **Karta qo'shish qulayligi:** "+ Karta qo'shish" bosilganda kursor darhol yozish maydoniga o'tadi; Enter bosilsa karta qo'shiladi, Shift+Enter yangi qator ochadi.
- **Ko'chirish:** kartani sichqoncha bilan boshqa ustunga sudrang yoki karta menyusidagi (⋮) **Ko'chirish** bandidan foydalaning. Menyuda yana **Tahrirlash**, **Batafsil** va **O'chirish** bor.
- **Ustunlar:** **+ Ustun qo'shish** tugmasi; ustun menyusida nomi, turi, joyi (chapga/o'ngga) o'zgartiriladi. Bo'sh ustungina o'chiriladi. Ustunlarni admin, loyiha muallifi va loyiha bo'limlarining boshliqlari boshqaradi.
- **Rahbariyat (CEO) va admin** istalgan bo'limda vazifa yoki karta ochadi va istalgan xodimga biriktiradi. Bo'limga a'zo bo'lmagani uchun ularga vazifa berilmaydi: bosh sahifada "Vazifalarim" o'rniga **"Men bergan vazifalar"** chiqadi, ro'yxatda esa **"Men bergan"** filtri bor.
- **Ustun turi** kartaning holatini belgilaydi: *Bajarildi/Tekshiruvda* - tekshiruvda, *Tasdiqlandi* - bajarilgan. Ariza bilan bog'langan karta shu ustunlarga o'tsa, ariza ham "bajarildi" bo'ladi.
- **O'chirish:** ish vaqti yozilgan yoki ariza bilan bog'langan kartani o'chirib bo'lmaydi - uni *To'xtatildi* ustuniga o'tkazing. Loyiha o'chirilsa, uning vazifalari **Barcha vazifalar** tabida qoladi.

## 4b. Rasm, fayllar va eslatmalar
- **Qayerga biriktiriladi:**
  - **Loyiha:** muqova rasmi.
  - **Karta (vazifa):** bitta rasm va bir nechta fayl.
  - **Kalendar belgisi:** bitta rasm va bir nechta fayl.
- **Qanday qo'shiladi:** "Tahrirlash" formasida tanlanadi. Fayllar karta yoki belgi sahifasida ko'rinadi. U yerda ularni yuklab olish, **✎ Tahrirlash** (nomini o'zgartirish yoki boshqa faylga almashtirish) va o'chirish mumkin (tahrirlash huquqi bo'lsa).
- **Ruxsat etilgan turlar:**
  - rasmlar: PNG, JPG, GIF, WEBP (5 MB gacha);
  - hujjatlar: PDF, Word, Excel, PowerPoint, ZIP, TXT, CSV (har biri 10 MB gacha, `.env`: `MOS_UPLOAD_MAX_MB`).
- **Tur tekshiruvi:** fayl turi nomiga emas, **mazmuniga** qarab tekshiriladi. Masalan, `.png` deb nomlangan HTML qabul qilinmaydi; SVG, HTML va EXE umuman qabul qilinmaydi.
- **Kim ko'radi:** faylni faqat o'sha loyiha, karta yoki belgini ko'ra oladigan odam ochadi. Boshqalar uchun bunday fayl umuman yo'qdek ko'rinadi.
- **Saqlash:** fayllar `data/uploads` papkasida saqlanadi va har kuni zaxiraga olinadi (`deploy/backup.sh`).

**Eslatmalar (🔔):**
- **Kartada:** "Eslatma" maydoni — muddat kuni, 1 yoki 3 kun oldin. Soati **Sozlamalar**dagi `reminder_time` (09:00).
- **Kalendar belgisida:** shu kuni, 1 kun yoki 1 hafta oldin, tanlangan soatda.
- **Kimga boradi:** kartada — ijrochiga; belgida — u qaratilgan hamma xodimga.
- **Qanday ishlaydi:** server har daqiqada tekshiradi, har bir eslatma bir marta yuboriladi. Server o'chiq turgan bo'lsa, 24 soatdan eski eslatmalar yuborilmaydi.

## 5. Kalendar
**Kalendar** sahifasi butun ekranni egallaydi (‹ › tugmalari bilan oy almashtiriladi).

- **Belgi qo'yish:** **+ Kun belgilash** tugmasini yoki kerakli kun ustidagi **+** belgisini bosing.
- **Kun sahifasi:** kun raqamini bossangiz, o'sha kungi barcha belgilar va har birini **kim ko'rishi** ochiladi.
- **Belgi yonidagi belgilar:** 🌐 — butun kompaniya, 👥 — tanlanganlar, 🔒 — faqat o'zim, ↻ — takrorlanadi.
- **Qidiruv:** kalendar tepasidagi maydonda sarlavha, izoh yoki tur nomi bo'yicha qidiriladi. U oy, yil va ro'yxatda ishlaydi.
- **Oy / Yil:** yuqoridagi tugma bilan almashtiriladi. Yillik ko'rinishda 12 ta oy jadvali va "Shu yildagi belgilar" ro'yxati bor.
- **Filtr ikki qadamli:**
  1. **Hammasi**, **Bo'limlar** yoki **Startaplar** tanlanadi.
  2. Bo'limlar yoki Startaplar tanlansa, yonida faqat o'sha turdagi ro'yxat chiqadi ("Barcha bo'limlar" yoki aniq bitta bo'lim; startaplar ham shunday).

Belgi formasida quyidagilar to'ldiriladi:
- **Sarlavha** va **turi:** muhim kun, topshiriq, uchrashuv yoki bayram. Ro'yxatda kerakli tur bo'lmasa, o'zingiz yozasiz (masalan, "Tug'ilgan kun"). Turi yonidagi rang tanlagichda qo'shilgan turning rangini o'zingiz tanlaysiz yoki keyin o'zgartirasiz. Standart turlarning rangi o'zgarmaydi. Yangi tur keyingi safar ro'yxatda qidirib topiladi.
- **Kim ko'radi:**
  - *Butun kompaniya*;
  - *Tanlanganlar* — dumaloq belgilarni bosib, bir nechta bo'lim va startapni tanlaysiz;
  - *Faqat o'zim* — shaxsiy eslatma.
- **Takrorlanish:** yo'q, *har oy* yoki *har yili* (tug'ilgan kun, bayram).
- **Havola:** faqat `https://`; masalan, uchrashuv havolasi.
- **Izoh:** topshiriq matni.

| Rol | Kalendarda nima qiladi |
|---|---|
| Asoschi, Administrator, Rahbariyat | Butun kompaniya, istalgan bo'lim va startap uchun belgilaydi. **O'tib ketgan kunlarga ham** belgi qo'ya oladi |
| Bo'lim boshlig'i | O'z bo'limi va o'z bo'limi ishtirok etayotgan startaplar uchun belgilaydi. Faqat **bugun va keyingi kunlarga** |
| Xodim | Faqat ko'radi: butun kompaniya belgilarini va o'z bo'limi yoki startapiga qaratilgan belgilarni |

Startapga qaratilgan belgini o'sha loyihada ishlayotgan bo'limlar xodimlari ko'radi. "Faqat o'zim" belgisini admin ham ko'rmaydi.

Yangi belgi qo'yilganda, unga qaratilgan xodimlarga bildirishnoma boradi. Belgini qo'ygan kishi, admin yoki tanlangan bo'limlarning boshlig'i uni tahrirlaydi va o'chiradi.

### 5a. Tadbir davomati (kim keldi, kim kelmadi)
Alohida "Davomat" bo'limi yo'q: davomat kalendar belgisiga (yig'ilish, tadbir) bog'langan.
- **Yoqish:** belgi formasida **Davomat → "Kim keldi - belgilanadi"** tanlanadi.
- **Belgilash:** tadbir kuni va undan keyin belgi sahifasida qaratilgan xodimlar ro'yxati chiqadi. Har biri uchun *Keldi*, *Kechikdi*, *Kelmadi* yoki *Sababli* belgilanadi; "Hammasi keldi" tugmasi ham bor. Takrorlanadigan belgida har sana alohida belgilanadi.
- **Kim ko'radi va belgilaydi:** rahbariyat (CEO), asoschi, admin, belgi muallifi, tanlangan bo'limlarning boshliqlari va formada **"Davomatni yana kim ko'radi"** ro'yxatida tanlangan odamlar.
- **Oddiy xodim:** boshqalarning holatini **ko'rmaydi**, faqat o'zinikini ko'radi.

## 5b. Messenger
- **Tepada - "Biz haqimizda" bloki:** chapda M Company logotipi, o'ngda kompaniya haqida matn (`company_about`) va **"Inner Circle'ga qo'shilish"** tugmasi (`company_channel_url`).
- Uning ostida uchta tab: **Bo'limlar | Rahbarlar | Bo'lim rahbarlari**.
  - **Bo'limlar:** har bir bo'lim kartasida logotip, qisqacha ma'lumot, xodimlar soni; tugmalar tartibi - avval **"Kanalga qo'shilish"**, keyin **"Ariza yuborish"**.
  - **Rahbarlar:** asoschi (SOS tugmasi bilan) va rahbariyat (CEO). Ularga to'g'ridan-to'g'ri xabar yoziladi, uni faqat o'sha rahbar o'qiydi.
  - **Bo'lim rahbarlari:** boshliq kartasi bosilsa, uning bo'limidagi xodimlar ro'yxati ochiladi; boshliqqa ham, xodimlarga ham yozish mumkin.
- **Kanal havolasi:** bo'limniki **Bo'limlar → Tahrirlash → Yopiq kanal havolasi** maydonida beriladi (faqat `https://`). Havola berilmagan bo'lsa, tugma o'rnida "Kanal hali ulanmagan" yozuvi chiqadi.
- **Anonim yuborish olib tashlangan:** har bir xabar va fikrda muallif ko'rinadi.
- **SOS** tugmasi asoschiga murojaat yuboradi va uni faqat asoschi o'qiydi. Asoschi kimligi va u haqidagi matn **Sozlamalar**dagi `founder_email` va `founder_bio` kalitlarida.
- **Bo'lim sahifasi:** bo'lim kartasidagi **Xodimlar** tugmasi (yoki kartaning o'zi) bo'lim sahifasini ochadi. U yerda bo'lim haqida ma'lumot, **Kanalga qo'shilish** tugmasi va bo'lim xodimlari ro'yxati bor. Har bir xodimga **Yozish** orqali to'g'ridan-to'g'ri xabar yuboriladi; xabarni faqat qabul qiluvchining o'zi o'qiydi. Pastdagi yopiladigan blokda xodim haqida boshliqqa fikr yoziladi (xodimning o'zi buni ko'rmaydi).
- **Tarjimalar:** kodda yangilangan standart matnlar server qayta ishga tushganda bazaga avtomatik yoziladi. Admin **Tarjimalar** sahifasida o'zgartirgan matnlar esa saqlanib qoladi.
- **Kelganlar:** boshliqlar va rahbariyat kelgan xabarlarni **Messenger → Kelganlar** sahifasida ko'radi. Ijobiy/salbiy bo'linishi olib tashlangan.

## 6. Sozlamalar (faqat admin)
| Kalit | Ma'nosi |
|---|---|
| `base_domain` / `main_host` | Asosiy domen va umumiy sahifa manzili |
| `use_subdomains` | `1` bo'lsa, havolalar subdomenga olib boradi |
| `cookie_domain` | `.mcompany.uz` bo'lsa, bitta login barcha subdomenlarda ishlaydi |
| `currency`, `session_hours` | Pul birligi va kirish necha soat amal qilishi |
| `timezone` | Kompaniya vaqt mintaqasi: `Asia/Tashkent` (standart) yoki `+05:00`. Sanalar, eslatmalar va barcha vaqtlar shu bo'yicha, server mintaqasi ahamiyatsiz |
| `work_start`, `work_end`, `late_grace_min` | Ish boshlanishi/tugashi va kechikish uchun ruxsat etilgan daqiqalar |

**Tarjimalar** sahifasida har bir matnni o'zbek, rus va ingliz tillarida o'zgartirish mumkin. **Audit jurnali**da kim, nimani, qachon o'zgartirgani (oldin va keyin) ko'rinadi.

## 7. Bo'lim tizimlari
**Tizimlar** sahifasida har bir bo'limning tizimi turadi va xodim faqat o'z bo'limlarinikini ko'radi. Alohida ishlaydigan tizimni (masalan, `os.falco.uz` dagi Falco OS) **Admin → Tizimlarni ulash** orqali qo'shasiz. U yerdagi **maxfiy kalit**ni o'sha tizimning sozlamasiga qo'yasiz (batafsil: `docs/SSO_ULASH.md`). Shundan keyin xodim u tizimni parolsiz ochadi. Kalit tarqalib ketsa, "Yangi kalit yaratish" belgisini qo'yib saqlang.

## 8. Xavfsizlik bo'yicha eslatmalar
- Ishga tushirgandan keyin **barcha demo parollarni almashtiring**. Har bir xodim o'z parolini **Mening profilim** sahifasida (yon paneldagi ismi ustiga bosib) almashtiradi.
- Parol unutilsa, admin xodimni tahrirlab yangi parol qo'yadi.
- 5 marta noto'g'ri parol kiritilsa, o'sha hisob 15 daqiqaga bloklanadi. Barcha urinishlar Audit jurnalida ko'rinadi.
- Zaxira nusxa har kuni soat 03:30 da avtomatik olinadi (`/var/backups/m-os`, 30 kun saqlanadi).

## 10. v2: Daromad mashinasi

Asos: "M Company OS v2 — yangilangan dizayn va topshirish hujjati" (20.11.2026). Menyu 4 guruh: **Mening ishim, Daromad, Kompaniya, Admin**.

### Ranklar (eski rollar o'rniga)
| Rank | Kim | Asosiy huquqlar |
|---|---|---|
| I Asoschi | Founder & CEO | Hammasi; chegaradan yuqorini tasdiqlaydi; narxlar, o'rinlar, venture sinfi |
| II Kengash | COO va bo'lim boshliqlari | O'z birligi + Kengash paneli; COO chegaradan pastni tasdiqlaydi |
| III Lead | Jamoa rahbari | O'z jamoasi |
| IV Mutaxassis | Dasturchi, sotuvchi va h.k. | O'z ishlari, lidlari va bitimlari |
| V Hissa qo'shuvchi | Frilanser, Falco a'zosi | Faqat biriktirilgan loyiha |

Admin — rank emas, texnik rol: hamma sozlamani ko'radi, lekin pul va boshqaruv qarorlarini **tasdiqlamaydi**. Rank **Xodimlar → Tahrirlash** sahifasida beriladi; eski rollar avtomatik ko'chirilgan (asoschi → I, rahbariyat/boshliq → II, xodim → IV).

### Daromad guruhi
- **Savdo:** voronka (Yangi → Aloqa → Taklif → Muzokara → Yutildi / Yutqazildi), lidlar (yangi lid mas'ulga bildirishnoma + Telegram), mijoz kartasi (xizmatlar, MRR, to'lovlar), paketlar va narxlar (faqat Asoschi). Chegirma `discount_limit_pct` dan oshsa yoki marja loyihada `margin_min_project`, retainerda `margin_min_retainer` dan past bo'lsa — bitim Asoschi tasdig'iga ketadi va tasdiqsiz "Yutildi" bo'lmaydi.
- **Retainerlar:** faol soni, MRR, oylik churn (maqsad `churn_target_pct`). Hisob-fakturalar har oy oldindan chiqariladi; "To'landi" bosilsa tushum avtomatik kiritiladi.
- **Pul va tasdiqlar:** har bir tushum va to'lov 24 soat ichida kiritiladi. Chiqim tasdiqdan o'tadi: `approval_threshold` (5 mln) dan past → COO, teng/yuqori → Asoschi, venture/grant puli → doim Asoschi. Grant va investitsiya venture hisobiga yoziladi va daromadga qo'shilmaydi. Oyni yopish tugmasi va moliya qoidalari (ish haqi ≤ 50%, zaxira ≥ 3 oy, marjalar, 5-sanagacha yopilish) qizil/yashil ko'rinadi. Har bir qaror qarorlar jurnaliga yoziladi.
- **Kengash paneli:** oy daromadi va maqsad, takrorlanuvchi ulush, bankdagi pul va runway, voronka, eng yirik bitimlar, kutilayotgan tasdiqlar, topshirilmagan hisobotlar, har bir o'rinning north-star plitkasi. Asoschi ko'rinishi faqat chegaradan yuqori tasdiqlar, o'rin o'zgarishlari va venture ko'riklarini ko'rsatadi.
- **Hisobot shakllari:** kunlik (COO → Asoschi) va haftalik (boshliq → COO). Topshirilmasa bildirishnoma va Telegram eslatma.

### Kompaniya guruhi
- **Tashkiliy tuzilma:** 14 ta o'rin (egasi, zaxira egasi, holat, north-star, qaror huquqlari, limit), org chart, rol katalogi, KPI (70% dan past — bonus yo'q; savdo bo'lmagan o'rinlar uchun 120% chegarasi), maosh (oylik + KPI bonusi + komissiya, faqat tushgan pul), qarorlar jurnali. O'rinlarni faqat Asoschi o'zgartiradi.
- **Bo'limlar:** turi (Ofis, Engine, Foundation, Venture, Zaxira), yuridik shaxs, P&L yoki xarajat markazi, boshliq o'rni. Zaxira birlik (X Department) faqat adminga ko'rinadi.
- **Venturelar:** sinf (Core, Showcase, Pauza, Topshirilgan) — Core ko'pi bilan 3 ta; lead, daromad, grant, investitsiya, M ulushi, choraklik ko'rik.
- **Arizalar:** yangi tur **Pul so'rovi** — Pul va tasdiqlarga yo'naltiriladi.
- **Vazifalar:** har bir vazifa o'ringa bog'lanadi.
- **Ro'yxatdan o'tish:** IP shartnomasiga rozilik majburiy.
- **Hisobotlar:** oylik P&L har bir birlik va venture uchun, moliya qoidalari.

### Sozlamalar (Admin → Sozlamalar)
`approval_threshold`, `discount_limit_pct`, `margin_min_project`, `margin_min_retainer`, `payroll_max_pct`, `reserve_months`, `close_day`, `revenue_target_usd`, `usd_rate`, `recurring_target_pct`, `churn_target_pct`, `kpi_floor_pct`, `kpi_cap_pct`, `telegram_bot_token`.

**Telegram:** `telegram_bot_token` ga bot tokenini kiriting, har bir xodim profilida "Telegram chat ID" ni to'ldiring. Bo'sh bo'lsa xabar yuborilmaydi, tizim odatdagidek ishlaydi.
