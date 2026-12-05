# Bo'lim tizimini M OS ga ulash (bitta kirish — SSO)

Har bir bo'limning o'z tizimi bor. M OS ularning hammasini **bitta joyga** yig'adi:

| Bo'lim | Tizim | Qayerda ishlaydi | Qanday ochiladi |
|---|---|---|---|
| Falco | Falco OS | `os.falco.uz` (alohida) | M OS → "Ochish" → token bilan, parolsiz |
| M Tech, Media, Marketing, Sales, Finance, Operations, HR, M Culture, M Academy | "<Bo'lim> OS" | M OS ichida, `<bo'lim>.mcompany.uz` | M OS → "Ochish" → bo'lim sahifasi |

Yangi alohida tizim qo'shish: **Admin → Tizimlarni ulash → + Yangi tizim**.

## Qanday ishlaydi

1. Xodim M OS'da "Falco OS → Ochish" tugmasini bosadi.
2. M OS tekshiradi: xodim Falco bo'limi a'zosimi (yoki admin/rahbariyat)? Bo'lmasa, 403.
3. M OS 60 soniya amal qiladigan, imzolangan token yaratadi va brauzerni bu manzilga yuboradi:
   `https://os.falco.uz/sso?token=...`
4. Falco OS tokenni **maxfiy kalit** bilan tekshiradi va xodimni o'zida tizimga kiritadi.

Token ichidagi ma'lumotlar (JWT, HS256):

```json
{
  "iss": "m-os", "aud": "falco-os",
  "sub": "sevara@mcompany.uz", "uid": 13, "name": "Sevara Olimova",
  "role": "head", "dept": "falco", "dept_role": "head", "lang": "uz",
  "iat": 1763540000, "exp": 1763540060, "jti": "bir-martalik-raqam"
}
```

`dept_role` qiymatlari: `head` (bo'lim boshlig'i), `member` (xodim), `admin`, `viewer` (rahbariyat, faqat ko'rish).

## Falco OS tomonida nima qilish kerak

**1-qadam.** M OS'da: Admin → Tizimlarni ulash → Falco OS → **Maxfiy kalit**ni nusxalang.

**2-qadam.** Falco OS serverida kalitni muhit o'zgaruvchisiga qo'ying (`.env` faylga):

```bash
M_OS_SSO_SECRET=bu_yerga_kalitni_qoying
```

**3-qadam.** Falco OS'ga `/sso` sahifasini qo'shing. Quyida 2 xil variant bor: Falco OS qaysi tilda yozilganiga qarab birini tanlaysiz.

### Node.js (Express)

```js
// npm i jsonwebtoken
const jwt = require("jsonwebtoken");
const used = new Set(); // ishlatilgan jti (bitta token bir marta)

app.get("/sso", async (req, res) => {
  try {
    const data = jwt.verify(req.query.token, process.env.M_OS_SSO_SECRET, {
      algorithms: ["HS256"], audience: "falco-os", issuer: "m-os",
    });
    if (used.has(data.jti)) return res.status(401).send("Token ishlatilgan");
    used.add(data.jti);
    // Falco OS dagi foydalanuvchini email bo'yicha topamiz yoki yaratamiz:
    const user = await findOrCreateUser({ email: data.sub, name: data.name, role: data.dept_role });
    req.session.userId = user.id;            // Falco OS ning o'z sessiyasi
    const next = (req.query.next || "/").startsWith("/") ? req.query.next || "/" : "/";
    res.redirect(next);
  } catch (e) {
    res.status(401).send("Kirish rad etildi: " + e.message);
  }
});
```

### Python (Flask yoki Django)

```python
# pip install pyjwt
import jwt, os
from flask import request, redirect, session, abort

USED = set()

@app.get("/sso")
def sso():
    try:
        data = jwt.decode(request.args["token"], os.environ["M_OS_SSO_SECRET"],
                          algorithms=["HS256"], audience="falco-os", issuer="m-os")
    except Exception as e:
        abort(401, f"Kirish rad etildi: {e}")
    if data["jti"] in USED:
        abort(401, "Token ishlatilgan")
    USED.add(data["jti"])
    user = find_or_create_user(email=data["sub"], name=data["name"], role=data["dept_role"])
    session["user_id"] = user.id
    nxt = request.args.get("next", "/")
    return redirect(nxt if nxt.startswith("/") else "/")
```

**4-qadam.** Tekshirish: M OS'ga Falco bo'limi xodimi bo'lib kiring (masalan, demo `sevara@mcompany.uz`), so'ng **Tizimlar → Falco OS → Ochish** tugmasini bosing. Falco OS parol so'ramasdan ochilishi kerak.

## Keyingi bosqich: Falco OS ni M OS ichiga ko'chirish

1. Falco OS kodi va bazasini ko'rib chiqamiz: qaysi bo'limlar (modullar) bor.
2. Har bir modulni navbat bilan M OS ichiga o'tkazamiz. Bunda Falco OS'dagi ichki "bo'limlar" M OS'dagi bo'limlarga mos keladi. Admin → Tizimlarni ulash'da holat **"Ko'chirilmoqda"** bo'ladi.
3. Hammasi ko'chirilgach, holat **"M OS ichida"** ga o'zgaradi, `os.falco.uz` esa `falco.mcompany.uz` ga yo'naltiriladi.

Telegram bot va falco.uz sayti o'zgarmaydi: bot faqat yangi manzilga murojaat qiladi.
