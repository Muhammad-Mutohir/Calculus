"""Messenger: "Biz haqimizda", asoschi bloki va bo'lim kartalari (Madinai Fozila).

Manba: "MOS Department Cards — Madinai Fozila" (25.11.2026). Kartalar ichki: mijozlar identifikatsiya nomlarini ko'rmaydi.
Bo'lim boshlig'i kartani har chorakda ko'rib chiqadi; Maqsad (Purpose) o'zgarishini Kengash tasdiqlaydi.
[qavs ichidagi] joylar - boshliq to'ldiradigan raqamlar.
"""
from . import db

# Messenger'dagi tartib: 0 Kengash ... 10 Falco
ORDER = ("office", "finance", "sales", "tech", "media", "marketing", "operations", "culture", "shield", "venture", "falco")
NAMES = {"office": "Council", "finance": "M Finance", "sales": "M Sales", "tech": "M Tech", "media": "M Media",
         "marketing": "M Marketing", "operations": "M Operations", "culture": "M Culture", "shield": "M Shield",
         "venture": "M Venture", "falco": "Falco"}
NEW_UNITS = {   # bazada bo'lmasa yaratiladi: kod -> (rang, birlik turi)
    "shield": ("#475569", "foundation"),
    "venture": ("#3B2A8C", "venture"),
}
MERGED = ("hr", "academy")   # HR -> M Culture, M Academy -> Falco: a'zosi bo'lmasa Messenger ro'yxatida ko'rsatilmaydi (bazada o'zgarmaydi)


# ------------------------------------------------------------------ kompaniya
ABOUT = {
    "en": {
        "kicker": "About us", "title": "M Company", "tagline": "Not just a workplace. A system.",
        "intro": "We build automation, sales and growth systems that help businesses in Uzbekistan work smarter and grow faster.",
        "mission_l": "Mission", "mission": "To build Uzbekistan's most powerful automation company, uniting sales, marketing and technology.",
        "how_l": "How we work: Madinai Fozila",
        "how": ["Every role is defined. Everyone knows what they own.",
                "Worth follows responsibility. Rank is earned by carrying more.",
                "We lead through reason, order and mastery, not dominance.",
                "The system works with or without any one person."],
        "milestone_l": "Our first milestone", "milestone": "$1M a year, built on recurring revenue.",
        "channel": "Open general channel",
    },
    "uz": {
        "kicker": "Biz haqimizda", "title": "M Company", "tagline": "Shunchaki ish joyi emas. Tizim.",
        "intro": "Biz O'zbekistondagi bizneslar aqlliroq ishlashi va tezroq o'sishi uchun avtomatlashtirish, savdo va o'sish tizimlarini quramiz.",
        "mission_l": "Missiya", "mission": "Savdo, marketing va texnologiyani birlashtirib, O'zbekistondagi eng kuchli avtomatlashtirish kompaniyasini qurish.",
        "how_l": "Qanday ishlaymiz: Madinai Fozila",
        "how": ["Har bir rol aniq belgilangan. Har kim nimaga mas'ul ekanini biladi.",
                "Insonning qadri mas'uliyati bilan o'lchanadi. Martaba ko'proq mas'uliyat olish orqali qo'lga kiritiladi.",
                "Biz hukmronlik bilan emas, aql, tartib va mahorat bilan yetaklaymiz.",
                "Tizim har qanday bir inson bilan ham, usiz ham ishlaydi."],
        "milestone_l": "Birinchi marra", "milestone": "yiliga 1 million dollar, doimiy daromad asosida.",
        "channel": "Umumiy kanalni ochish",
    },
    "ru": {
        "kicker": "О нас", "title": "M Company", "tagline": "Не просто место работы. Система.",
        "intro": "Мы строим системы автоматизации, продаж и роста, которые помогают бизнесу в Узбекистане работать умнее и расти быстрее.",
        "mission_l": "Миссия", "mission": "Построить самую сильную компанию по автоматизации в Узбекистане, объединив продажи, маркетинг и технологии.",
        "how_l": "Как мы работаем: Madinai Fozila",
        "how": ["Каждая роль определена. Каждый знает, за что отвечает.",
                "Ценность человека следует за его ответственностью. Ранг зарабатывают, беря на себя больше.",
                "Мы ведём разумом, порядком и мастерством, а не доминированием.",
                "Система работает с любым отдельным человеком и без него."],
        "milestone_l": "Первый рубеж", "milestone": "$1 млн в год на основе регулярной выручки.",
        "channel": "Открыть общий канал",
    },
}

FOUNDER = {
    "en": {
        "kicker": "Founder", "title": "Founder & CEO, M Company",
        "bio": "5+ years in sales and marketing. Built and scaled multiple call centers and teams, then founded M Company "
               "to unite sales, marketing and technology in one system.",
        "why_l": "Why I built M",
        "why": "I am building a system that runs without me. One that helps people make better choices through learning and a "
               "practical view of life, so they live by deliberate choice, not by circumstance, and excel in whatever they do.",
        "write": "Write to founder", "inner": "Inner Circle", "sos": "SOS",
        "sos_note": "SOS is for emergencies only: a security breach, legal threat, client crisis, personal safety or an ethics issue. "
                    "It reaches the founder and the COO at once. For everything else, use Write.",
    },
    "uz": {
        "kicker": "Asoschi", "title": "M Company asoschisi va bosh direktori",
        "bio": "Savdo va marketingda 5 yildan ortiq tajriba. Bir nechta call-markaz va jamoalarni qurib, kengaytirgan, so'ng savdo, "
               "marketing va texnologiyani yagona tizimga birlashtirish uchun M Company'ni tashkil etgan.",
        "why_l": "Nega M'ni qurdim",
        "why": "Men o'zimsiz ham ishlaydigan tizim quryapman. Bu tizim insonlarga bilim va amaliy dunyoqarash orqali to'g'ri tanlov "
               "qilishga yordam beradi: toki ular sharoitga qarab emas, ongli tanlov bilan yashasin va qaysi sohada bo'lmasin "
               "yuksak natijaga erishsin.",
        "write": "Asoschiga yozish", "inner": "Inner Circle", "sos": "SOS",
        "sos_note": "SOS faqat favqulodda holatlar uchun: kiberxavfsizlik buzilishi, huquqiy tahdid, mijoz bilan inqiroz, inson "
                    "xavfsizligi yoki axloqiy masala. Xabar bir vaqtda asoschi va COO'ga boradi. Boshqa barcha masalalar uchun "
                    "«Yozish» bo'limidan foydalaning.",
    },
    "ru": {
        "kicker": "Основатель", "title": "Основатель и генеральный директор M Company",
        "bio": "Более 5 лет в продажах и маркетинге. Построил и масштабировал несколько колл-центров и команд, затем основал "
               "M Company, чтобы объединить продажи, маркетинг и технологии в одну систему.",
        "why_l": "Зачем я построил M",
        "why": "Я строю систему, которая работает без меня. Она помогает людям делать лучший выбор через знания и практичный "
               "взгляд на жизнь, чтобы они жили осознанным выбором, а не обстоятельствами, и достигали высот в любом деле.",
        "write": "Написать основателю", "inner": "Inner Circle", "sos": "SOS",
        "sos_note": "SOS только для экстренных случаев: взлом, юридическая угроза, кризис с клиентом, личная безопасность или "
                    "этический вопрос. Сообщение сразу получают основатель и COO. Для всего остального используйте «Написать».",
    },
}

LABELS = {
    "en": {"purpose": "Purpose", "function": "Function", "duties": "Responsibilities of members", "goal": "Goal",
           "success": "We succeed when"},
    "uz": {"purpose": "Maqsad", "function": "Vazifasi", "duties": "A'zolarning mas'uliyati", "goal": "Natija ko'rsatkichi",
           "success": "Biz muvaffaqiyatga erishgan bo'lamiz, qachonki"},
    "ru": {"purpose": "Цель", "function": "Функция", "duties": "Ответственность участников", "goal": "Ориентир",
           "success": "Мы добились успеха, когда"},
}


# ------------------------------------------------------------------ bo'lim kartalari
def _c(identity, en, uz, ru):
    return {"identity": identity, "en": en, "uz": uz, "ru": ru}


CARDS = {
    "office": _c("Kengash", {
        "purpose": "To guide M through reason and order, so every department knows its direction and no decision depends on one person's mood.",
        "function": ["Sets direction, priorities and the Perfect State Protocol", "Allocates capital and approves spending above 5M UZS",
                     "Appoints and removes department heads; decides venture gates"],
        "duties": ["Founder: doctrine, capital, appointments, ventures, key relationships",
                   "COO: runs daily operations, coordinates heads, reports daily to the founder"],
        "goal": "A company that reaches its milestones without daily founder input. Measure: weeks the company runs on its rules alone [target].",
        "success": "heads decide confidently inside their scope and bring only real capital and people decisions to the Council.",
    }, {
        "purpose": "M'ni aql va tartib bilan boshqarish: har bir bo'lim yo'nalishini bilsin, hech bir qaror bir odamning kayfiyatiga bog'liq bo'lmasin.",
        "function": ["Yo'nalish, ustuvorliklar va Mukammal Davlat Protokolini belgilaydi", "Kapitalni taqsimlaydi va 5 mln so'mdan ortiq xarajatni tasdiqlaydi",
                     "Bo'lim boshliqlarini tayinlaydi va almashtiradi; venture bosqichlari bo'yicha qaror qiladi"],
        "duties": ["Asoschi: doktrina, kapital, tayinlovlar, venturelar, asosiy munosabatlar",
                   "COO: kundalik ishni yuritadi, boshliqlarni muvofiqlashtiradi, asoschiga har kuni hisobot beradi"],
        "goal": "Asoschining kundalik aralashuvisiz marralarga yetadigan kompaniya. O'lchov: kompaniya faqat o'z qoidalari bilan ishlagan haftalar [maqsad].",
        "success": "boshliqlar o'z doirasida ishonch bilan qaror qiladi va Kengashga faqat haqiqiy kapital va kadr masalalarini olib keladi.",
    }, {
        "purpose": "Вести M разумом и порядком, чтобы каждый отдел знал своё направление и ни одно решение не зависело от настроения одного человека.",
        "function": ["Задаёт направление, приоритеты и Протокол Совершенного Государства", "Распределяет капитал и утверждает расходы свыше 5 млн сумов",
                     "Назначает и снимает руководителей отделов; решает по этапам венчуров"],
        "duties": ["Основатель: доктрина, капитал, назначения, венчуры, ключевые отношения",
                   "COO: ведёт ежедневную работу, координирует руководителей, ежедневно отчитывается основателю"],
        "goal": "Компания, которая достигает рубежей без ежедневного участия основателя. Мера: недели работы только по своим правилам [цель].",
        "success": "руководители уверенно решают в своих рамках и несут в Совет только реальные вопросы капитала и людей.",
    }),
    "finance": _c("Xazina", {
        "purpose": "To guard M's resources and put every sum where it creates the most value.",
        "function": ["Books, cash flow, budgets and reserves", "Separate accounts for services and for each venture",
                     "Pay, invoicing, taxes and financial reporting"],
        "duties": ["Every transaction recorded in MOS the same day", "Monthly report to the Council: revenue, costs, cash, reserve months",
                   "Flag any spending outside budget before it happens"],
        "goal": "[months] of operating costs held in reserve; monthly report delivered by [day] of each month.",
        "success": "the Council can make any money decision from numbers that are current, correct and trusted.",
    }, {
        "purpose": "M resurslarini qo'riqlash va har bir so'mni eng ko'p qiymat yaratadigan joyga qo'yish.",
        "function": ["Buxgalteriya, pul oqimi, byudjet va zaxiralar", "Xizmatlar va har bir venture uchun alohida hisoblar",
                     "Maosh, hisob-fakturalar, soliqlar va moliyaviy hisobot"],
        "duties": ["Har bir tranzaksiya o'sha kuniyoq MOS'ga yoziladi", "Kengashga oylik hisobot: daromad, xarajat, pul, zaxira oylari",
                   "Byudjetdan tashqari har qanday xarajat oldindan bildiriladi"],
        "goal": "[oy] oylik operatsion xarajat zaxirada; oylik hisobot har oyning [kun]-sanasigacha.",
        "success": "Kengash istalgan pul qarorini dolzarb, to'g'ri va ishonchli raqamlar asosida qabul qila oladi.",
    }, {
        "purpose": "Беречь ресурсы M и направлять каждую сумму туда, где она создаёт больше всего ценности.",
        "function": ["Учёт, денежный поток, бюджеты и резервы", "Отдельные счета для услуг и для каждого венчура",
                     "Зарплаты, счета, налоги и финансовая отчётность"],
        "duties": ["Каждая операция вносится в MOS в тот же день", "Ежемесячный отчёт Совету: выручка, расходы, деньги, месяцы резерва",
                   "Любой расход вне бюджета согласуется заранее"],
        "goal": "[месяцев] операционных расходов в резерве; ежемесячный отчёт к [числу] каждого месяца.",
        "success": "Совет может принять любое денежное решение по актуальным, верным и надёжным цифрам.",
    }),
    "sales": _c("Karvon", {
        "purpose": "Like the Silk Road caravans, to carry M's value to the market and bring back the revenue that keeps the whole city alive.",
        "function": ["Finds, qualifies and closes clients for CRM, websites, automation and marketing",
                     "Turns one-off projects into recurring deals: subscriptions, retainers, profit-share", "Keeps every lead and deal in MOS"],
        "duties": ["Every lead logged and followed up within [hours]", "Every deal offered with a recurring option",
                   "Honest forecasts: no deal counted before it is signed"],
        "goal": "$[amount] monthly revenue, with [percent]% recurring.",
        "success": "next month's revenue is mostly secured before the month begins.",
    }, {
        "purpose": "Ipak yo'li karvonlari kabi M qiymatini bozorga olib borish va butun shaharni tirik saqlaydigan daromadni olib qaytish.",
        "function": ["CRM, sayt, avtomatlashtirish va marketing uchun mijoz topadi, saralaydi va bitim tuzadi",
                     "Bir martalik loyihalarni doimiy bitimga aylantiradi: obuna, retainer, foydadan ulush", "Har bir lid va bitimni MOS'da yuritadi"],
        "duties": ["Har bir lid [soat] ichida yoziladi va javob beriladi", "Har bir bitim doimiy variant bilan taklif qilinadi",
                   "Halol prognoz: imzolanmagan bitim hisobga olinmaydi"],
        "goal": "Oyiga $[summa] daromad, shundan [foiz]% doimiy.",
        "success": "keyingi oy daromadining katta qismi oy boshlanishidan oldin ta'minlangan bo'ladi.",
    }, {
        "purpose": "Как караваны Шёлкового пути, нести ценность M на рынок и возвращать выручку, которая держит весь город живым.",
        "function": ["Находит, квалифицирует и закрывает клиентов на CRM, сайты, автоматизацию и маркетинг",
                     "Превращает разовые проекты в регулярные сделки: подписки, ретейнеры, доля прибыли", "Ведёт каждый лид и сделку в MOS"],
        "duties": ["Каждый лид записан и отработан в течение [часов]", "Каждая сделка предлагается с регулярным вариантом",
                   "Честный прогноз: сделка не считается до подписания"],
        "goal": "$[сумма] выручки в месяц, из них [процент]% регулярной.",
        "success": "выручка следующего месяца в основном обеспечена до его начала.",
    }),
    "tech": _c("Me'mor", {
        "purpose": "To be the architects of the systems M and its clients live in, built to last and to work without us.",
        "function": ["Delivers client projects: CRM, websites, bots, automation", "Builds and secures MOS",
                     "Turns the CRM into a repeatable subscription product"],
        "duties": ["Ship on the agreed date, at the agreed quality", "Reuse before rebuilding: every solution becomes a component",
                   "Document what you build so someone else can run it"],
        "goal": "[percent]% of projects delivered on time; CRM product live for [number] subscription clients.",
        "success": "a client's system runs for months without needing us, and they still choose to pay us.",
    }, {
        "purpose": "M va uning mijozlari yashaydigan tizimlarning me'morlari bo'lish: uzoq yashaydigan va bizsiz ham ishlaydigan tizimlar.",
        "function": ["Mijoz loyihalarini topshiradi: CRM, sayt, bot, avtomatlashtirish", "MOS'ni quradi va himoya qiladi",
                     "CRM'ni takrorlanadigan obuna mahsulotiga aylantiradi"],
        "duties": ["Kelishilgan sanada, kelishilgan sifatda topshirish", "Qaytadan qurishdan oldin qayta foydalanish: har bir yechim komponentga aylanadi",
                   "Qurganingni hujjatlashtir, toki boshqa odam ham yurgiza olsin"],
        "goal": "Loyihalarning [foiz]% vaqtida topshiriladi; CRM mahsuloti [son] ta obunachi mijozda ishlaydi.",
        "success": "mijozning tizimi oylab bizsiz ishlaydi, u esa baribir bizga to'lashni tanlaydi.",
    }, {
        "purpose": "Быть архитекторами систем, в которых живут M и её клиенты: долговечных и работающих без нас.",
        "function": ["Сдаёт клиентские проекты: CRM, сайты, боты, автоматизация", "Строит и защищает MOS",
                     "Превращает CRM в повторяемый продукт по подписке"],
        "duties": ["Сдавать в оговорённый срок и в оговорённом качестве", "Сначала переиспользуй, потом строй: каждое решение становится компонентом",
                   "Документируй построенное, чтобы им мог управлять другой"],
        "goal": "[процент]% проектов сданы вовремя; CRM работает у [число] клиентов по подписке.",
        "success": "система клиента месяцами работает без нас, а он всё равно выбирает платить нам.",
    }),
    "media": _c("Sado", {
        "purpose": "To be M's voice, carrying its message, its brand and its people's work outward with quality that earns attention.",
        "function": ["Creative, content, branding, design and video", "Social channels for M, the ventures and Falco",
                     "Trends and brand ideas; leads the Marketing team until it becomes its own department"],
        "duties": ["Content calendar planned [weeks] ahead and kept", "Every piece on brand and approved before publishing",
                   "Weekly review with Mergan: make the next batch from what performed"],
        "goal": "Revenue attributed to campaigns (shared with Mergan); [number] quality pieces a week; audience growth of [percent]% a quarter.",
        "success": "people recognize M's work before they see the logo.",
    }, {
        "purpose": "M'ning ovozi bo'lish: uning xabarini, brendini va odamlarining ishini e'tiborga loyiq sifat bilan tashqariga yetkazish.",
        "function": ["Kreativ, kontent, brending, dizayn va video", "M, venturelar va Falco ijtimoiy tarmoqlari",
                     "Trendlar va brend g'oyalari; Marketing alohida bo'lim bo'lguncha unga rahbarlik qiladi"],
        "duties": ["Kontent kalendari [hafta] oldindan rejalanadi va bajariladi", "Har bir ish brendga mos va chop etishdan oldin tasdiqlangan",
                   "Mergan bilan haftalik tahlil: keyingi to'plam natija bergan ishdan qilinadi"],
        "goal": "Kampaniyalardan kelgan daromad (Mergan bilan umumiy); haftasiga [son] ta sifatli ish; har chorak auditoriya [foiz]% o'sadi.",
        "success": "odamlar M ishini logoni ko'rmasdan tanib oladi.",
    }, {
        "purpose": "Быть голосом M: нести её идеи, бренд и работу её людей наружу с качеством, которое заслуживает внимания.",
        "function": ["Креатив, контент, брендинг, дизайн и видео", "Соцсети M, венчуров и Falco",
                     "Тренды и идеи бренда; ведёт команду маркетинга, пока она не станет отдельным отделом"],
        "duties": ["Контент-план на [недель] вперёд и соблюдается", "Каждая работа в стиле бренда и утверждена до публикации",
                   "Еженедельный разбор с Mergan: следующую партию делаем из того, что сработало"],
        "goal": "Выручка от кампаний (общая с Mergan); [число] качественных работ в неделю; рост аудитории [процент]% за квартал.",
        "success": "люди узнают работу M раньше, чем видят логотип.",
    }),
    "marketing": _c("Mergan", {
        "purpose": "Like a marksman, to put M's message in front of the right people at the right cost, and measure every shot.",
        "function": ["Paid campaigns on Instagram, Facebook and Telegram", "Pixels, tracking, targeting and analytics",
                     "Ad management for clients, including profit-share deals"],
        "duties": ["Every campaign tracked from spend to lead to sale", "Weekly report: what won, what lost, what to cut",
                   "Give Sado the data for the next creatives"],
        "goal": "Cost per lead under [amount]; cost per customer under [amount]; revenue attributed to campaigns (shared with Sado).",
        "success": "every sum spent on ads can be traced to the result it produced.",
    }, {
        "purpose": "Mergan kabi M xabarini to'g'ri odamlarga to'g'ri narxda yetkazish va har bir o'qni o'lchash.",
        "function": ["Instagram, Facebook va Telegram'da pullik kampaniyalar", "Piksellar, kuzatuv, targeting va analitika",
                     "Mijozlar reklamasini yuritish, jumladan foydadan ulush bitimlari"],
        "duties": ["Har bir kampaniya xarajatdan lidgacha va sotuvgacha kuzatiladi", "Haftalik hisobot: nima yutdi, nima yutqazdi, nimani to'xtatish kerak",
                   "Sado'ga keyingi kreativlar uchun ma'lumot berish"],
        "goal": "Lid narxi [summa]dan past; mijoz narxi [summa]dan past; kampaniyalardan kelgan daromad (Sado bilan umumiy).",
        "success": "reklamaga sarflangan har bir so'mni u bergan natijagacha kuzatish mumkin.",
    }, {
        "purpose": "Как меткий стрелок, доносить идеи M нужным людям по правильной цене и измерять каждый выстрел.",
        "function": ["Платные кампании в Instagram, Facebook и Telegram", "Пиксели, трекинг, таргетинг и аналитика",
                     "Ведение рекламы клиентов, включая сделки с долей прибыли"],
        "duties": ["Каждая кампания отслеживается от расхода до лида и продажи", "Еженедельный отчёт: что выиграло, что проиграло, что отключить",
                   "Давать Sado данные для следующих креативов"],
        "goal": "Цена лида ниже [сумма]; цена клиента ниже [сумма]; выручка от кампаний (общая с Sado).",
        "success": "каждую сумму, потраченную на рекламу, можно проследить до её результата.",
    }),
    "operations": _c("Nizom", {
        "purpose": "To turn M's rules into daily order, so work flows on time and nothing depends on memory or luck.",
        "function": ["Coordinates work across departments", "Contracts, documents, payroll administration and procurement",
                     "Runs schedules, deadlines and the operating rhythm in MOS"],
        "duties": ["Every task in MOS has an owner and a deadline", "Problems escalated early, with a proposed fix",
                   "Processes written down so anyone can run them"],
        "goal": "[percent]% of tasks closed on time; every core process documented by [date].",
        "success": "the company runs smoothly on an ordinary day without anyone having to chase anyone.",
    }, {
        "purpose": "M qoidalarini kundalik tartibga aylantirish: ish vaqtida oqsin, hech narsa xotira yoki omadga bog'liq bo'lmasin.",
        "function": ["Bo'limlararo ishni muvofiqlashtiradi", "Shartnomalar, hujjatlar, maosh ma'muriyati va xaridlar",
                     "MOS'da jadval, muddatlar va ish ritmini yuritadi"],
        "duties": ["MOS'dagi har bir vazifaning egasi va muddati bor", "Muammolar erta, taklif qilingan yechim bilan ko'tariladi",
                   "Jarayonlar yozib qo'yiladi, toki istalgan odam yurgiza olsin"],
        "goal": "Vazifalarning [foiz]% vaqtida yopiladi; har bir asosiy jarayon [sana]gacha hujjatlashtiriladi.",
        "success": "oddiy kunda kompaniya hech kim hech kimning orqasidan yugurmasdan silliq ishlaydi.",
    }, {
        "purpose": "Превращать правила M в ежедневный порядок, чтобы работа шла вовремя и ничто не зависело от памяти или удачи.",
        "function": ["Координирует работу между отделами", "Договоры, документы, администрирование зарплат и закупки",
                     "Ведёт расписание, сроки и рабочий ритм в MOS"],
        "duties": ["У каждой задачи в MOS есть владелец и срок", "Проблемы поднимаются рано и с предложением решения",
                   "Процессы записаны, чтобы их мог вести любой"],
        "goal": "[процент]% задач закрыты вовремя; все ключевые процессы описаны к [дата].",
        "success": "в обычный день компания работает гладко, и никому не нужно никого подгонять.",
    }),
    "culture": _c("Fozil", {
        "purpose": "To help every member become fozil, a person of virtue and mastery, and to keep M a calling rather than just a payroll.",
        "function": ["Selection, onboarding and the Perfect State induction", "Training, workshops and the M Library",
                     "The rank ladder, recognition and team health"],
        "duties": ["Every newcomer onboarded within their first week", "Recognition tied to real results, never given to everyone equally",
                   "Reviews run fairly and on schedule; heads judge, Fozil keeps the process fair"],
        "goal": "Top performers retained; [percent]% of leaders promoted from inside; team survey score of [score] or higher.",
        "success": "people stay because they are growing, and bring others they respect.",
    }, {
        "purpose": "Har bir a'zoga fozil, ya'ni fazilat va mahorat egasi bo'lishga yordam berish va M'ni shunchaki maosh emas, da'vat sifatida saqlash.",
        "function": ["Saralash, moslashtirish (onboarding) va Mukammal Davlat bilan tanishtirish", "O'qitish, seminarlar va M Kutubxonasi",
                     "Rank zinapoyasi, rag'batlantirish va jamoa salomatligi"],
        "duties": ["Har bir yangi xodim birinchi haftasida moslashtiriladi", "Rag'bat haqiqiy natijaga bog'liq, hech qachon hammaga teng berilmaydi",
                   "Baholash adolatli va o'z vaqtida: boshliqlar baholaydi, Fozil jarayonning adolatini saqlaydi"],
        "goal": "Eng yaxshi xodimlar saqlanadi; rahbarlarning [foiz]% ichkaridan ko'tariladi; jamoa so'rovnomasi bahosi [ball] va undan yuqori.",
        "success": "odamlar o'sayotgani uchun qoladi va o'zlari hurmat qiladigan odamlarni olib keladi.",
    }, {
        "purpose": "Помочь каждому стать fozil, человеком добродетели и мастерства, и сохранять M призванием, а не просто зарплатой.",
        "function": ["Отбор, адаптация и введение в Совершенное Государство", "Обучение, воркшопы и M Library",
                     "Лестница рангов, признание и здоровье команды"],
        "duties": ["Каждый новичок адаптирован в первую неделю", "Признание привязано к реальным результатам и никогда не раздаётся всем поровну",
                   "Оценки честные и по графику: судят руководители, Fozil следит за честностью процесса"],
        "goal": "Лучшие остаются; [процент]% руководителей выращены изнутри; оценка командного опроса [балл] и выше.",
        "success": "люди остаются, потому что растут, и приводят тех, кого уважают.",
    }),
    "shield": _c("Qalqon", {
        "purpose": "To protect everything M builds: its ideas, its brands, its agreements and its systems.",
        "function": ["Contracts, IP and trademark registration, equity agreements", "Compliance with laws and regulations",
                     "MOS security: access control, backups, security testing"],
        "duties": ["No contract signed without Shield review", "Access removed the same day someone leaves",
                   "Security incidents reported immediately, never hidden"],
        "goal": "All core brands registered by [date]; zero unreviewed contracts; access review every [months].",
        "success": "nothing M has built can be taken, copied or broken into.",
    }, {
        "purpose": "M qurgan hamma narsani himoya qilish: g'oyalari, brendlari, kelishuvlari va tizimlari.",
        "function": ["Shartnomalar, intellektual mulk va tovar belgisini ro'yxatdan o'tkazish, ulush kelishuvlari", "Qonun va qoidalarga muvofiqlik",
                     "MOS xavfsizligi: kirish nazorati, zaxira nusxalar, xavfsizlik testlari"],
        "duties": ["Qalqon ko'rib chiqmagan shartnoma imzolanmaydi", "Xodim ketgan kuniyoq kirish huquqi olib tashlanadi",
                   "Xavfsizlik hodisalari darhol bildiriladi, hech qachon yashirilmaydi"],
        "goal": "Barcha asosiy brendlar [sana]gacha ro'yxatdan o'tgan; ko'rib chiqilmagan shartnoma nol; kirish huquqlari har [oy]da tekshiriladi.",
        "success": "M qurgan hech narsani tortib olib, ko'chirib yoki buzib kirib bo'lmaydi.",
    }, {
        "purpose": "Защищать всё, что строит M: идеи, бренды, договорённости и системы.",
        "function": ["Договоры, интеллектуальная собственность и регистрация товарных знаков, долевые соглашения",
                     "Соответствие законам и правилам", "Безопасность MOS: контроль доступа, резервные копии, тесты безопасности"],
        "duties": ["Ни один договор не подписывается без проверки Qalqon", "Доступ снимается в день ухода сотрудника",
                   "Об инцидентах безопасности сообщают сразу и никогда не скрывают"],
        "goal": "Все ключевые бренды зарегистрированы к [дата]; ноль непроверенных договоров; проверка доступов каждые [месяцев].",
        "success": "ничто из построенного M нельзя отнять, скопировать или взломать.",
    }),
    "venture": _c("Bo'ston", {
        "purpose": "Like a garden, to plant new businesses, grow the strong ones and prune the weak, so M's future is larger than its present.",
        "function": ["Runs each startup as a separate business with its own head and team", "Wins grants, investment, incubation and acceleration",
                     "Applies stage gates and kill criteria at the monthly portfolio review"],
        "duties": ["Venture heads: own the product, customers, metrics and funding applications",
                   "Weekly update in MOS: three metrics, cash left, the main blocker",
                   "Report honestly; a missed target reported early is not a failure, a hidden one is"],
        "goal": "Every active venture passes its next gate on time; [number] grants or investments won per year.",
        "success": "at least one venture grows into its own company, with M Company as majority owner.",
    }, {
        "purpose": "Bo'ston kabi yangi bizneslarni ekish, kuchlilarini o'stirish va zaiflarini butash, toki M'ning kelajagi bugunidan katta bo'lsin.",
        "function": ["Har bir startapni o'z boshlig'i va jamoasi bo'lgan alohida biznes sifatida yuritadi", "Grant, investitsiya, inkubatsiya va akseleratsiyani yutib oladi",
                     "Oylik portfel tahlilida bosqich darvozalari va to'xtatish mezonlarini qo'llaydi"],
        "duties": ["Venture boshliqlari: mahsulot, mijozlar, ko'rsatkichlar va moliyalash arizalari uchun javob beradi",
                   "MOS'da haftalik yangilanish: uchta ko'rsatkich, qolgan pul, asosiy to'siq",
                   "Halol hisobot: erta aytilgan bajarilmagan maqsad muvaffaqiyatsizlik emas, yashirilgani esa muvaffaqiyatsizlik"],
        "goal": "Har bir faol venture keyingi darvozadan vaqtida o'tadi; yiliga [son] ta grant yoki investitsiya yutiladi.",
        "success": "kamida bitta venture alohida kompaniyaga aylanadi va M Company uning asosiy egasi bo'ladi.",
    }, {
        "purpose": "Как сад: сажать новые бизнесы, растить сильные и обрезать слабые, чтобы будущее M было больше её настоящего.",
        "function": ["Ведёт каждый стартап как отдельный бизнес со своим руководителем и командой", "Выигрывает гранты, инвестиции, инкубацию и акселерацию",
                     "Применяет этапные ворота и критерии закрытия на ежемесячном обзоре портфеля"],
        "duties": ["Руководители венчуров отвечают за продукт, клиентов, метрики и заявки на финансирование",
                   "Еженедельное обновление в MOS: три метрики, остаток денег, главный блокер",
                   "Честные отчёты: рано названная упущенная цель не провал, скрытая провал"],
        "goal": "Каждый активный венчур вовремя проходит следующие ворота; [число] грантов или инвестиций в год.",
        "success": "хотя бы один венчур вырастает в отдельную компанию, где M Company мажоритарный владелец.",
    }),
    "falco": _c("Falco", {
        "purpose": "Like a falcon, to find sharp young talent early and train it to fly, building the people and projects M's future will be made of.",
        "function": ["Attracts, helps, builds, tests and creates with students and young talent", "Competitions, hackathons and idea development",
                     "M Academy courses: teaching that earns and filters talent"],
        "duties": ["Every member works on a real task, not just events", "Projects tracked in MOS from idea to test result",
                   "The best people and projects are recommended to M departments and M Venture"],
        "goal": "[number] people hired into M from Falco per year; [number] projects graduated to M Venture; Academy revenue of $[amount].",
        "success": "M's best people say they started in Falco.",
    }, {
        "purpose": "Lochin kabi o'tkir yosh iste'dodlarni erta topib, uchishga o'rgatish va M kelajagini tashkil etadigan odamlar va loyihalarni yaratish.",
        "function": ["Talabalar va yosh iste'dodlarni jalb qiladi, yordam beradi, ular bilan quradi, sinaydi va yaratadi", "Musobaqalar, xakatonlar va g'oyalarni rivojlantirish",
                     "M Academy kurslari: daromad keltiradigan va iste'dodni saralaydigan ta'lim"],
        "duties": ["Har bir a'zo faqat tadbirlarda emas, haqiqiy vazifa ustida ishlaydi", "Loyihalar g'oyadan test natijasigacha MOS'da kuzatiladi",
                   "Eng yaxshi odamlar va loyihalar M bo'limlari va M Venture'ga tavsiya qilinadi"],
        "goal": "Yiliga Falco'dan M'ga [son] kishi ishga olinadi; [son] ta loyiha M Venture'ga o'tadi; Academy daromadi $[summa].",
        "success": "M'ning eng yaxshi odamlari Falco'dan boshlaganini aytadi.",
    }, {
        "purpose": "Как сокол, рано находить острые молодые таланты и учить их летать, создавая людей и проекты, из которых будет состоять будущее M.",
        "function": ["Привлекает, поддерживает, строит, тестирует и создаёт вместе со студентами и молодыми талантами",
                     "Соревнования, хакатоны и развитие идей", "Курсы M Academy: обучение, которое зарабатывает и отбирает таланты"],
        "duties": ["Каждый участник работает над реальной задачей, а не только на мероприятиях", "Проекты отслеживаются в MOS от идеи до результата теста",
                   "Лучшие люди и проекты рекомендуются отделам M и M Venture"],
        "goal": "[число] человек из Falco нанято в M за год; [число] проектов перешли в M Venture; выручка Academy $[сумма].",
        "success": "лучшие люди M говорят, что начинали в Falco.",
    }),
}


def _lang(lang):
    return lang if lang in ("uz", "ru", "en") else "uz"


def about(lang):
    return ABOUT[_lang(lang)]


def founder_text(lang):
    return FOUNDER[_lang(lang)]


def labels(lang):
    return LABELS[_lang(lang)]


def card(code, lang):
    c = CARDS.get(code)
    if not c:
        return None, ""
    return c[_lang(lang)], c["identity"]


def sort_key(d):
    code = d["code"] if "code" in d.keys() else ""
    return (ORDER.index(code) if code in ORDER else 50, d["name"])


# ------------------------------------------------------------------ bir martalik ko'chirish
def ensure():
    """Bir marta: nomlar, tavsif va yangi bo'limlar (M Shield, M Venture). Hech narsa o'chirilmaydi va yashirilmaydi. Bayroq: migrations jadvalida 'dept_cards_v1'."""
    db.ex("CREATE TABLE IF NOT EXISTS migrations (key TEXT PRIMARY KEY, applied_at TEXT NOT NULL)")
    if db.q1("SELECT 1 FROM migrations WHERE key='dept_cards_v1'"):
        return False
    if not db.q1("SELECT 1 FROM departments LIMIT 1"):
        return False                          # bo'sh baza: seed hali ishlamagan
    now = db.now()
    for code, name in NAMES.items():
        row = db.q1("SELECT * FROM departments WHERE code=?", (code,))
        uz = CARDS[code]["uz"]["purpose"]
        if row:
            db.ex("UPDATE departments SET name=?, description=?, is_hidden=0, is_active=1 WHERE id=?", (name, uz, row["id"]))
        elif code in NEW_UNITS:
            color, typ = NEW_UNITS[code]
            sub = code if not db.q1("SELECT 1 FROM departments WHERE subdomain=?", (code,)) else f"{code}-unit"
            db.ex("""INSERT INTO departments(code, name, subdomain, color, description, unit_type, is_hidden, created_at)
                     VALUES (?,?,?,?,?,?,0,?)""", (code, name, sub, color, uz, typ, now))
    db.ex("INSERT INTO migrations(key, applied_at) VALUES ('dept_cards_v1', ?)", (now,))
    return True


def listed(d, members):
    """Messenger ro'yxatida ko'rsatilsinmi: HR va M Academy faqat a'zosi bo'lsa."""
    return not (d["code"] in MERGED and members == 0)


# Telegram kanallar (qo'shilish so'rovi bilan - "Group Approval" havolalari). Bir marta yoziladi: 'channels_v1'.
CHANNELS = {
    "office": "https://t.me/+3AaVx1g_IHtmMTFi",       # M Council
    "sales": "https://t.me/+WEvOTVuSmYE4MzEy",
    "tech": "https://t.me/+T7CNHtgrNiI1MTQy",
    "media": "https://t.me/+_qMpt4v_WaA1NDEy",
    "marketing": "https://t.me/+uxqXurdBu44wYTgy",
    "finance": "https://t.me/+K-m_GvC01u82MzRi",
    "operations": "https://t.me/+XsCxMbFuMMk1ODJi",
    "culture": "https://t.me/+7mJbl_A6FQI1YTc6",
    "shield": "https://t.me/+_9WmnXiVqSwxMGVi",
    "venture": "https://t.me/+nuAKx1Qj0p1lMzUy",
    "falco": "https://t.me/+BXrv-wDTsMM2MTky",
}
INNER_CIRCLE = "https://t.me/+EWip9VLqK3U4MDZi"


def ensure_channels():
    """Bir marta: bo'lim kanallari va M Inner Circle havolasi. Keyin admin o'zi o'zgartira oladi."""
    db.ex("CREATE TABLE IF NOT EXISTS migrations (key TEXT PRIMARY KEY, applied_at TEXT NOT NULL)")
    if db.q1("SELECT 1 FROM migrations WHERE key='channels_v1'") or not db.q1("SELECT 1 FROM departments LIMIT 1"):
        return False
    for code, url in CHANNELS.items():
        db.ex("UPDATE departments SET channel_url=? WHERE code=?", (url, code))
    if db.q1("SELECT 1 FROM settings WHERE key='company_channel_url'"):
        db.ex("UPDATE settings SET value=? WHERE key='company_channel_url'", (INNER_CIRCLE,))
    else:
        db.ex("INSERT INTO settings(key, value) VALUES ('company_channel_url', ?)", (INNER_CIRCLE,))
    db.ex("INSERT INTO migrations(key, applied_at) VALUES ('channels_v1', ?)", (db.now(),))
    return True


# Yangi logotiplar (M belgisi + yonida matn): Council - siyoh, Culture - firuza, Venture - oltin V. Bir marta: 'logos_v2'.
LOGOS = {"office": "m-council.png", "culture": "m-culture.png", "venture": "m-venture.png"}


def ensure_logos():
    db.ex("CREATE TABLE IF NOT EXISTS migrations (key TEXT PRIMARY KEY, applied_at TEXT NOT NULL)")
    if db.q1("SELECT 1 FROM migrations WHERE key='logos_v2'") or not db.q1("SELECT 1 FROM departments LIMIT 1"):
        return False
    for code, fn in LOGOS.items():
        db.ex("UPDATE departments SET logo=? WHERE code=?", (fn, code))
    db.ex("UPDATE departments SET color='#0E7C7B' WHERE code='culture'")
    db.ex("UPDATE departments SET color='#3B2A8C' WHERE code='venture'")
    db.ex("INSERT INTO migrations(key, applied_at) VALUES ('logos_v2', ?)", (db.now(),))
    return True


# 2.34: Finance (Reserve line), Shield (Lamellar), Falco (o'z rangi) - yangi logotiplar va ranglar. Bir marta: 'logos_v3'.
LOGOS_V3 = {"finance": ("m-finance.png", "#14563F"), "shield": ("m-shield.png", "#24303C"), "falco": ("m-falco.png", "#A88850")}
DARK_BOX = {"falco": "#09291B"}   # logo qutisi o'z rangida (Falco - alohida dunyo)


def ensure_logos_v3():
    db.ex("CREATE TABLE IF NOT EXISTS migrations (key TEXT PRIMARY KEY, applied_at TEXT NOT NULL)")
    if db.q1("SELECT 1 FROM migrations WHERE key='logos_v3'") or not db.q1("SELECT 1 FROM departments LIMIT 1"):
        return False
    for code, (fn, color) in LOGOS_V3.items():
        db.ex("UPDATE departments SET logo=?, color=? WHERE code=?", (fn, color, code))
    db.ex("INSERT INTO migrations(key, applied_at) VALUES ('logos_v3', ?)", (db.now(),))
    return True

