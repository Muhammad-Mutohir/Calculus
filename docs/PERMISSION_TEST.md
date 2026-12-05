# Ruxsatlar testi hisoboti

Avtomatik yaratildi: `python3 -m tests.test_permissions`. Har bir rol bilan tizimga kirib, har bir ekran ochildi.

Belgilar: **200** — ochiladi, **403** — ruxsat yo'q. "narx/xarajat" — sahifada ko'ringan so'mdagi summalar soni; 🔒 — yashirilgan soatlik narx.

| Ekran | admin | executive | head | member |
|---|---|---|---|---|
| Bosh sahifa | **200** — 5 qator, 2 ta narx/xarajat | **200** — 5 qator, 2 ta narx/xarajat | **200** — 6 qator, 2 ta narx/xarajat | **200** — 8 qator, 0 ta narx/xarajat |
| Kalendar | **200** — 7 qator, 0 ta narx/xarajat, 1 ta 🔒 yashirin | **200** — 7 qator, 0 ta narx/xarajat, 1 ta 🔒 yashirin | **200** — 6 qator, 0 ta narx/xarajat, 1 ta 🔒 yashirin | **200** — 7 qator, 0 ta narx/xarajat, 1 ta 🔒 yashirin |
| Messenger | **200** — 0 ta narx/xarajat | **200** — 0 ta narx/xarajat | **200** — 0 ta narx/xarajat | **200** — 0 ta narx/xarajat |
| Messenger: kelgan fikrlar | **200** — 2 qator, 0 ta narx/xarajat | **200** — 2 qator, 0 ta narx/xarajat | **200** — 1 qator, 0 ta narx/xarajat | **403** |
| Bo'limlar | **200** — 12 karta, 0 ta narx/xarajat | **200** — 11 karta, 0 ta narx/xarajat | **200** — 1 karta, 0 ta narx/xarajat | **200** — 2 karta, 0 ta narx/xarajat |
| M Tech sahifasi | **200** — 9 qator, 4 ta narx/xarajat | **200** — 9 qator, 4 ta narx/xarajat | **200** — 9 qator, 4 ta narx/xarajat | **200** — 8 qator, 1 ta narx/xarajat, 2 ta 🔒 yashirin |
| Media sahifasi | **200** — 6 qator, 4 ta narx/xarajat | **200** — 6 qator, 4 ta narx/xarajat | **403** | **200** — 6 qator, 1 ta narx/xarajat, 2 ta 🔒 yashirin |
| Xodimlar | **200** — 12 qator, 0 ta narx/xarajat | **200** — 12 qator, 0 ta narx/xarajat | **200** — 3 qator, 0 ta narx/xarajat | **200** — 5 qator, 0 ta narx/xarajat |
| Arizalar | **200** — 0 ta narx/xarajat | **200** — 0 ta narx/xarajat | **200** — 3 qator, 0 ta narx/xarajat | **200** — 2 qator, 0 ta narx/xarajat |
| Yangi ariza | **200** — 0 ta narx/xarajat | **200** — 0 ta narx/xarajat | **200** — 0 ta narx/xarajat | **200** — 0 ta narx/xarajat |
| Vazifalar: loyihalar | **200** — 0 ta narx/xarajat | **200** — 0 ta narx/xarajat | **200** — 0 ta narx/xarajat | **200** — 0 ta narx/xarajat |
| Vazifalar: barchasi | **200** — 10 karta, 0 ta narx/xarajat | **200** — 10 karta, 0 ta narx/xarajat | **200** — 4 karta, 0 ta narx/xarajat | **200** — 6 karta, 0 ta narx/xarajat |
| Loyiha: Falco | **200** — 26 qator, 12 ta narx/xarajat | **200** — 26 qator, 12 ta narx/xarajat | **200** — 18 qator, 4 ta narx/xarajat | **200** — 18 qator, 3 ta narx/xarajat |
| Hisobotlar | **200** — 31 qator, 38 ta narx/xarajat | **200** — 31 qator, 38 ta narx/xarajat | **200** — 9 qator, 8 ta narx/xarajat | **200** — 2 qator, 2 ta narx/xarajat |
| Tizimlar (portal) | **200** — 0 ta narx/xarajat | **200** — 0 ta narx/xarajat | **200** — 0 ta narx/xarajat | **200** — 0 ta narx/xarajat |
| Falco OS ni ochish (SSO) | **302** → `os.falco.uz/sso?token=…` | **302** → `os.falco.uz/sso?token=…` | **403** | **403** |
| Admin: Audit | **200** — 17 qator, 0 ta narx/xarajat | **403** | **403** | **403** |
| Admin: Sozlamalar | **200** — 0 ta narx/xarajat | **403** | **403** | **403** |

Foydalanuvchilar:

- **admin** — Tizim Administratori, `admin@mcompany.uz`
- **executive** — Aziz Karimov (rahbariyat), `ceo@mcompany.uz`
- **head** — Jasur Tursunov (M Tech boshlig'i), `jasur@mcompany.uz`
- **member** — Bekzod Yusupov (M Tech xodimi, 2-bo'lim: Media), `bekzod@mcompany.uz`

## Tekshiruvlar natijasi

Jami: **147** test, xato: **0**.

- ✅ `AddColumnDialogTest.test_dialog_and_full_column` — Doska: "Ustun qo'shish" oynasi - nom, tur, rasm, tavsif, muddat, eslatma, mas'ul.
- ✅ `AdminOnlyTest.test_admin_pages` 
- ✅ `AuditFixesTest.test_cannot_gain_venture_access_by_linking` — To'liq tekshiruvda topilgan kamchiliklar: huquq orttirish, yo'naltirish, parol taxmini, sozlamalar, rollar jadvali.
- ✅ `AuditFixesTest.test_file_has_single_strict_csp` — To'liq tekshiruvda topilgan kamchiliklar: huquq orttirish, yo'naltirish, parol taxmini, sozlamalar, rollar jadvali.
- ✅ `AuditFixesTest.test_logout_other_devices` — To'liq tekshiruvda topilgan kamchiliklar: huquq orttirish, yo'naltirish, parol taxmini, sozlamalar, rollar jadvali.
- ✅ `AuditFixesTest.test_no_backslash_open_redirect` — To'liq tekshiruvda topilgan kamchiliklar: huquq orttirish, yo'naltirish, parol taxmini, sozlamalar, rollar jadvali.
- ✅ `AuditFixesTest.test_password_change_guess_limited` — To'liq tekshiruvda topilgan kamchiliklar: huquq orttirish, yo'naltirish, parol taxmini, sozlamalar, rollar jadvali.
- ✅ `AuditFixesTest.test_permissions_page_lists_new_modules` — To'liq tekshiruvda topilgan kamchiliklar: huquq orttirish, yo'naltirish, parol taxmini, sozlamalar, rollar jadvali.
- ✅ `AuditFixesTest.test_role_change_ends_sessions` — To'liq tekshiruvda topilgan kamchiliklar: huquq orttirish, yo'naltirish, parol taxmini, sozlamalar, rollar jadvali.
- ✅ `AuditFixesTest.test_settings_values_validated` — To'liq tekshiruvda topilgan kamchiliklar: huquq orttirish, yo'naltirish, parol taxmini, sozlamalar, rollar jadvali.
- ✅ `BoardTest.test_add_card_move_and_status` — Vazifalar: loyihalar (doskalar), ustunlar, kartalar, sudrab ko'chirish va ruxsatlar.
- ✅ `BoardTest.test_columns_managed_by_head_only` — Vazifalar: loyihalar (doskalar), ustunlar, kartalar, sudrab ko'chirish va ruxsatlar.
- ✅ `BoardTest.test_create_board_rules` — Vazifalar: loyihalar (doskalar), ustunlar, kartalar, sudrab ko'chirish va ruxsatlar.
- ✅ `BoardTest.test_delete_card_and_board_keeps_tasks` — Vazifalar: loyihalar (doskalar), ustunlar, kartalar, sudrab ko'chirish va ruxsatlar.
- ✅ `BoardTest.test_outsider_cannot_touch_board` — Vazifalar: loyihalar (doskalar), ustunlar, kartalar, sudrab ko'chirish va ruxsatlar.
- ✅ `BoardTest.test_seed_board_visible_only_to_its_departments` — Vazifalar: loyihalar (doskalar), ustunlar, kartalar, sudrab ko'chirish va ruxsatlar.
- ✅ `CalendarAudienceTest.test_calendar_search` — Kalendar: kim ko'radi (hammaga / tanlangan bo'lim va startaplar / faqat o'zim), takrorlanish, o'tgan kunlar, filtr.
- ✅ `CalendarAudienceTest.test_chosen_several_departments` — Kalendar: kim ko'radi (hammaga / tanlangan bo'lim va startaplar / faqat o'zim), takrorlanish, o'tgan kunlar, filtr.
- ✅ `CalendarAudienceTest.test_custom_kind_typed_by_user` — Kalendar: kim ko'radi (hammaga / tanlangan bo'lim va startaplar / faqat o'zim), takrorlanish, o'tgan kunlar, filtr.
- ✅ `CalendarAudienceTest.test_day_page_shows_who_sees` — Kalendar: kim ko'radi (hammaga / tanlangan bo'lim va startaplar / faqat o'zim), takrorlanish, o'tgan kunlar, filtr.
- ✅ `CalendarAudienceTest.test_event_attendance_only_for_managers` — Kalendar: kim ko'radi (hammaga / tanlangan bo'lim va startaplar / faqat o'zim), takrorlanish, o'tgan kunlar, filtr.
- ✅ `CalendarAudienceTest.test_filter_by_department_and_startup` — Kalendar: kim ko'radi (hammaga / tanlangan bo'lim va startaplar / faqat o'zim), takrorlanish, o'tgan kunlar, filtr.
- ✅ `CalendarAudienceTest.test_head_cannot_mark_past_executive_can` — Kalendar: kim ko'radi (hammaga / tanlangan bo'lim va startaplar / faqat o'zim), takrorlanish, o'tgan kunlar, filtr.
- ✅ `CalendarAudienceTest.test_link_must_be_http` — Kalendar: kim ko'radi (hammaga / tanlangan bo'lim va startaplar / faqat o'zim), takrorlanish, o'tgan kunlar, filtr.
- ✅ `CalendarAudienceTest.test_list_switch_month_year` — Kalendar: kim ko'radi (hammaga / tanlangan bo'lim va startaplar / faqat o'zim), takrorlanish, o'tgan kunlar, filtr.
- ✅ `CalendarAudienceTest.test_private_only_creator` — Kalendar: kim ko'radi (hammaga / tanlangan bo'lim va startaplar / faqat o'zim), takrorlanish, o'tgan kunlar, filtr.
- ✅ `CalendarAudienceTest.test_startup_audience` — Kalendar: kim ko'radi (hammaga / tanlangan bo'lim va startaplar / faqat o'zim), takrorlanish, o'tgan kunlar, filtr.
- ✅ `CalendarAudienceTest.test_two_step_filter` — Kalendar: kim ko'radi (hammaga / tanlangan bo'lim va startaplar / faqat o'zim), takrorlanish, o'tgan kunlar, filtr.
- ✅ `CalendarAudienceTest.test_year_view` — Kalendar: kim ko'radi (hammaga / tanlangan bo'lim va startaplar / faqat o'zim), takrorlanish, o'tgan kunlar, filtr.
- ✅ `CalendarAudienceTest.test_yearly_and_monthly_repeat` — Kalendar: kim ko'radi (hammaga / tanlangan bo'lim va startaplar / faqat o'zim), takrorlanish, o'tgan kunlar, filtr.
- ✅ `CalendarTest.test_bad_month_param` — Kalendar: boshliq va undan yuqorisi belgilaydi, xodim faqat ko'radi.
- ✅ `CalendarTest.test_everyone_sees_calendar` — Kalendar: boshliq va undan yuqorisi belgilaydi, xodim faqat ko'radi.
- ✅ `CalendarTest.test_head_marks_own_department_only` — Kalendar: boshliq va undan yuqorisi belgilaydi, xodim faqat ko'radi.
- ✅ `CalendarTest.test_member_cannot_create` — Kalendar: boshliq va undan yuqorisi belgilaydi, xodim faqat ko'radi.
- ✅ `CalendarTest.test_member_cannot_edit_or_delete` — Kalendar: boshliq va undan yuqorisi belgilaydi, xodim faqat ko'radi.
- ✅ `CalendarTest.test_member_notified` — Kalendar: boshliq va undan yuqorisi belgilaydi, xodim faqat ko'radi.
- ✅ `CalendarTest.test_member_sees_own_dept_and_company_events` — Kalendar: boshliq va undan yuqorisi belgilaydi, xodim faqat ko'radi.
- ✅ `DashboardTest.test_executive_sees_all_departments_no_cost` — Bosh sahifa: bo'limlar va tizimlari bitta blokda, soat/xarajat ko'rsatkichlari yo'q, yaqin tadbirlar bor.
- ✅ `DashboardTest.test_member_sees_merged_block` — Bosh sahifa: bo'limlar va tizimlari bitta blokda, soat/xarajat ko'rsatkichlari yo'q, yaqin tadbirlar bor.
- ✅ `DbLockTest.test_duplicate_reminder_keeps_db_writable` — Takroriy eslatma yoki xato yozuv bazani boshqa oqimlar uchun qulflab qo'ymasligi ("database is locked").
- ✅ `DbLockTest.test_failed_write_is_rolled_back` — Takroriy eslatma yoki xato yozuv bazani boshqa oqimlar uchun qulflab qo'ymasligi ("database is locked").
- ✅ `DbLockTest.test_viewers_are_clickable_chips` — Takroriy eslatma yoki xato yozuv bazani boshqa oqimlar uchun qulflab qo'ymasligi ("database is locked").
- ✅ `DeptSystemsSSOTest.test_every_department_has_a_system` — Bo'lim tizimi (Falco OS) faqat o'sha bo'lim a'zolariga bitta kirish bilan ochiladi.
- ✅ `DeptSystemsSSOTest.test_expired_token_rejected` — Bo'lim tizimi (Falco OS) faqat o'sha bo'lim a'zolariga bitta kirish bilan ochiladi.
- ✅ `DeptSystemsSSOTest.test_falco_head_role_passed` — Bo'lim tizimi (Falco OS) faqat o'sha bo'lim a'zolariga bitta kirish bilan ochiladi.
- ✅ `DeptSystemsSSOTest.test_falco_member_gets_signed_token` — Bo'lim tizimi (Falco OS) faqat o'sha bo'lim a'zolariga bitta kirish bilan ochiladi.
- ✅ `DeptSystemsSSOTest.test_internal_system_opens_department_workspace` — Bo'lim tizimi (Falco OS) faqat o'sha bo'lim a'zolariga bitta kirish bilan ochiladi.
- ✅ `DeptSystemsSSOTest.test_other_department_cannot_open` — Bo'lim tizimi (Falco OS) faqat o'sha bo'lim a'zolariga bitta kirish bilan ochiladi.
- ✅ `DeptSystemsSSOTest.test_secret_visible_only_to_admin` — Bo'lim tizimi (Falco OS) faqat o'sha bo'lim a'zolariga bitta kirish bilan ochiladi.
- ✅ `DeptSystemsSSOTest.test_systems_page_shows_only_own` — Bo'lim tizimi (Falco OS) faqat o'sha bo'lim a'zolariga bitta kirish bilan ochiladi.
- ✅ `FilesTest.test_board_cover_image` — Fayllar: turi mazmunidan tekshiriladi, faqat ruxsati borlarga beriladi; eslatmalar bir marta ketadi.
- ✅ `FilesTest.test_disguised_and_forbidden_files_rejected` — Fayllar: turi mazmunidan tekshiriladi, faqat ruxsati borlarga beriladi; eslatmalar bir marta ketadi.
- ✅ `FilesTest.test_reminders_sent_once` — Fayllar: turi mazmunidan tekshiriladi, faqat ruxsati borlarga beriladi; eslatmalar bir marta ketadi.
- ✅ `FilesTest.test_task_files_download_and_delete` — Fayllar: turi mazmunidan tekshiriladi, faqat ruxsati borlarga beriladi; eslatmalar bir marta ketadi.
- ✅ `FilesTest.test_too_large_upload` — Fayllar: turi mazmunidan tekshiriladi, faqat ruxsati borlarga beriladi; eslatmalar bir marta ketadi.
- ✅ `HardeningTest.test_allowed_hosts` — Qo'shimcha himoya: SEO fayllari, noindex, Origin, proksi sarlavhalari, ruxsat etilgan hostlar, .env.
- ✅ `HardeningTest.test_company_timezone` — Vaqt server mintaqasidan emas, 'timezone' sozlamasidan olinadi.
- ✅ `HardeningTest.test_cross_origin_post_blocked` — Qo'shimcha himoya: SEO fayllari, noindex, Origin, proksi sarlavhalari, ruxsat etilgan hostlar, .env.
- ✅ `HardeningTest.test_env_file_and_setting_override` — Qo'shimcha himoya: SEO fayllari, noindex, Origin, proksi sarlavhalari, ruxsat etilgan hostlar, .env.
- ✅ `HardeningTest.test_internal_pages_noindex` — Qo'shimcha himoya: SEO fayllari, noindex, Origin, proksi sarlavhalari, ruxsat etilgan hostlar, .env.
- ✅ `HardeningTest.test_proxy_headers_ignored_unless_trusted` — Qo'shimcha himoya: SEO fayllari, noindex, Origin, proksi sarlavhalari, ruxsat etilgan hostlar, .env.
- ✅ `HardeningTest.test_removed_sections_are_gone` — Qo'shimcha himoya: SEO fayllari, noindex, Origin, proksi sarlavhalari, ruxsat etilgan hostlar, .env.
- ✅ `HardeningTest.test_robots_sitemap_security_txt` — Qo'shimcha himoya: SEO fayllari, noindex, Origin, proksi sarlavhalari, ruxsat etilgan hostlar, .env.
- ✅ `HeadIsolationTest.test_cannot_accept_request_of_other_department` — Bo'lim boshlig'i boshqa bo'limlarni o'qiy olmaydi.
- ✅ `HeadIsolationTest.test_department_list_only_own` — Bo'lim boshlig'i boshqa bo'limlarni o'qiy olmaydi.
- ✅ `HeadIsolationTest.test_other_department_page_forbidden` — Bo'lim boshlig'i boshqa bo'limlarni o'qiy olmaydi.
- ✅ `HeadIsolationTest.test_other_department_subdomain_forbidden` — Bo'lim boshlig'i boshqa bo'limlarni o'qiy olmaydi.
- ✅ `HeadIsolationTest.test_people_of_other_departments_hidden` — Bo'lim boshlig'i boshqa bo'limlarni o'qiy olmaydi.
- ✅ `HeadIsolationTest.test_reports_only_own_department` — Bo'lim boshlig'i boshqa bo'limlarni o'qiy olmaydi.
- ✅ `HeadIsolationTest.test_tasks_of_other_departments_hidden` — Bo'lim boshlig'i boshqa bo'limlarni o'qiy olmaydi.
- ✅ `HeadIsolationTest.test_unrelated_request_forbidden` — Bo'lim boshlig'i boshqa bo'limlarni o'qiy olmaydi.
- ✅ `HeadIsolationTest.test_venture_cost_only_own_department` — Bo'lim boshlig'i boshqa bo'limlarni o'qiy olmaydi.
- ✅ `HourlyCostTest.test_cannot_edit_user` — Xodim boshqa xodimning HourlyCost'ini o'qiy olmaydi.
- ✅ `HourlyCostTest.test_department_page_hides_costs` — Xodim boshqa xodimning HourlyCost'ini o'qiy olmaydi.
- ✅ `HourlyCostTest.test_head_sees_own_dept_cost_but_not_other_dept` — Xodim boshqa xodimning HourlyCost'ini o'qiy olmaydi.
- ✅ `HourlyCostTest.test_people_list_hides_costs` — Xodim boshqa xodimning HourlyCost'ini o'qiy olmaydi.
- ✅ `HourlyCostTest.test_profile_hides_other_cost` — Xodim boshqa xodimning HourlyCost'ini o'qiy olmaydi.
- ✅ `HourlyCostTest.test_profile_shows_own_cost` — Xodim boshqa xodimning HourlyCost'ini o'qiy olmaydi.
- ✅ `HourlyCostTest.test_reports_only_own` — Xodim boshqa xodimning HourlyCost'ini o'qiy olmaydi.
- ✅ `HourlyCostTest.test_venture_hides_budget_and_costs` — Xodim boshqa xodimning HourlyCost'ini o'qiy olmaydi.
- ✅ `LatestFixesTest.test_ceo_gives_tasks_and_cards` — CEO vazifa beradi, tur rangi, fayl tahrirlash.
- ✅ `LatestFixesTest.test_custom_kind_color` — CEO vazifa beradi, tur rangi, fayl tahrirlash.
- ✅ `LatestFixesTest.test_edit_file_rename_and_replace` — CEO vazifa beradi, tur rangi, fayl tahrirlash.
- ✅ `MessengerTest.test_anonymous_removed` — Messenger: xodim haqidagi fikr faqat o'sha bo'lim boshlig'iga (va rahbariyatga) boradi.
- ✅ `MessengerTest.test_cannot_rate_non_member_or_self` — Messenger: xodim haqidagi fikr faqat o'sha bo'lim boshlig'iga (va rahbariyatga) boradi.
- ✅ `MessengerTest.test_department_channels` — Messenger: xodim haqidagi fikr faqat o'sha bo'lim boshlig'iga (va rahbariyatga) boradi.
- ✅ `MessengerTest.test_everyone_opens_messenger` — Messenger: xodim haqidagi fikr faqat o'sha bo'lim boshlig'iga (va rahbariyatga) boradi.
- ✅ `MessengerTest.test_feedback_goes_to_head_not_employee` — Messenger: xodim haqidagi fikr faqat o'sha bo'lim boshlig'iga (va rahbariyatga) boradi.
- ✅ `MessengerTest.test_hero_on_top_three_tabs_channel_first` — Messenger: xodim haqidagi fikr faqat o'sha bo'lim boshlig'iga (va rahbariyatga) boradi.
- ✅ `MessengerTest.test_member_has_no_inbox` — Messenger: xodim haqidagi fikr faqat o'sha bo'lim boshlig'iga (va rahbariyatga) boradi.
- ✅ `MessengerTest.test_message_to_any_colleague_only_recipient_reads` — Messenger: xodim haqidagi fikr faqat o'sha bo'lim boshlig'iga (va rahbariyatga) boradi.
- ✅ `MessengerTest.test_no_sentiment_anymore` — Messenger: xodim haqidagi fikr faqat o'sha bo'lim boshlig'iga (va rahbariyatga) boradi.
- ✅ `MessengerTest.test_officers_tab_ceo_managers_tab_expand` — Messenger: xodim haqidagi fikr faqat o'sha bo'lim boshlig'iga (va rahbariyatga) boradi.
- ✅ `MessengerTest.test_requests_live_inside_messenger` — Messenger: xodim haqidagi fikr faqat o'sha bo'lim boshlig'iga (va rahbariyatga) boradi.
- ✅ `MessengerTest.test_sos_only_founder_reads` — Messenger: xodim haqidagi fikr faqat o'sha bo'lim boshlig'iga (va rahbariyatga) boradi.
- ✅ `OwnDepartmentOnlyTest.test_admin_and_executive_see_all` — Bo'limlar hammaga ko'rinmaydi: xodim va boshliq faqat o'z bo'limi(lari)da ishlaydi.
- ✅ `OwnDepartmentOnlyTest.test_colleague_second_department_hidden` — Bo'limlar hammaga ko'rinmaydi: xodim va boshliq faqat o'z bo'limi(lari)da ishlaydi.
- ✅ `OwnDepartmentOnlyTest.test_department_lists_and_switcher_show_only_own` — Bo'limlar hammaga ko'rinmaydi: xodim va boshliq faqat o'z bo'limi(lari)da ishlaydi.
- ✅ `OwnDepartmentOnlyTest.test_unrelated_department_sees_no_ventures_or_systems` — Bo'limlar hammaga ko'rinmaydi: xodim va boshliq faqat o'z bo'limi(lari)da ishlaydi.
- ✅ `PeopleTest.test_activity_only_for_managers` — Xodimlar: faqat ishchilar (CEO/admin yo'q), filtrlar, holat, faollik, yangi a'zo formasi va avatar.
- ✅ `PeopleTest.test_add_member_with_profile_and_avatar` — Xodimlar: faqat ishchilar (CEO/admin yo'q), filtrlar, holat, faollik, yangi a'zo formasi va avatar.
- ✅ `PeopleTest.test_cost_before_salary_start_is_zero` — Xodimlar: faqat ishchilar (CEO/admin yo'q), filtrlar, holat, faollik, yangi a'zo formasi va avatar.
- ✅ `PeopleTest.test_filters_and_search` — Xodimlar: faqat ishchilar (CEO/admin yo'q), filtrlar, holat, faollik, yangi a'zo formasi va avatar.
- ✅ `PeopleTest.test_member_form_validation` — Xodimlar: faqat ishchilar (CEO/admin yo'q), filtrlar, holat, faollik, yangi a'zo formasi va avatar.
- ✅ `PeopleTest.test_monthly_salary_sets_hourly_cost` — Xodimlar: faqat ishchilar (CEO/admin yo'q), filtrlar, holat, faollik, yangi a'zo formasi va avatar.
- ✅ `PeopleTest.test_only_workers_listed` — Xodimlar: faqat ishchilar (CEO/admin yo'q), filtrlar, holat, faollik, yangi a'zo formasi va avatar.
- ✅ `PeopleTest.test_salary_is_optional` — Xodimlar: faqat ishchilar (CEO/admin yo'q), filtrlar, holat, faollik, yangi a'zo formasi va avatar.
- ✅ `PeopleTest.test_toggle_active` — Xodimlar: faqat ishchilar (CEO/admin yo'q), filtrlar, holat, faollik, yangi a'zo formasi va avatar.
- ✅ `RegistrationTest.test_bots_blocked_silently` — Ro'yxatdan o'tish: ariza -> bo'lim boshlig'i tasdiqlaydi -> xodim kiradi; botlar va zaif parollar rad etiladi.
- ✅ `RegistrationTest.test_can_be_closed` — Ro'yxatdan o'tish: ariza -> bo'lim boshlig'i tasdiqlaydi -> xodim kiradi; botlar va zaif parollar rad etiladi.
- ✅ `RegistrationTest.test_existing_email_not_revealed` — Ro'yxatdan o'tish: ariza -> bo'lim boshlig'i tasdiqlaydi -> xodim kiradi; botlar va zaif parollar rad etiladi.
- ✅ `RegistrationTest.test_full_flow_head_approves` — Ro'yxatdan o'tish: ariza -> bo'lim boshlig'i tasdiqlaydi -> xodim kiradi; botlar va zaif parollar rad etiladi.
- ✅ `RegistrationTest.test_page_is_public_with_seo` — Ro'yxatdan o'tish: ariza -> bo'lim boshlig'i tasdiqlaydi -> xodim kiradi; botlar va zaif parollar rad etiladi.
- ✅ `RegistrationTest.test_password_policy` — Ro'yxatdan o'tish: ariza -> bo'lim boshlig'i tasdiqlaydi -> xodim kiradi; botlar va zaif parollar rad etiladi.
- ✅ `RegistrationTest.test_rate_limit_per_ip` — Ro'yxatdan o'tish: ariza -> bo'lim boshlig'i tasdiqlaydi -> xodim kiradi; botlar va zaif parollar rad etiladi.
- ✅ `RegistrationTest.test_reject_wipes_password` — Ro'yxatdan o'tish: ariza -> bo'lim boshlig'i tasdiqlaydi -> xodim kiradi; botlar va zaif parollar rad etiladi.
- ✅ `RegistrationTest.test_validation` — Ro'yxatdan o'tish: ariza -> bo'lim boshlig'i tasdiqlaydi -> xodim kiradi; botlar va zaif parollar rad etiladi.
- ✅ `RequestFlowTest.test_csrf_required` — M Tech xodimi Media'dan ariza so'raydi -> Media boshlig'i qabul qiladi -> ijrochi bajaradi -> arizachi tasdiqlaydi.
- ✅ `RequestFlowTest.test_full_flow` — M Tech xodimi Media'dan ariza so'raydi -> Media boshlig'i qabul qiladi -> ijrochi bajaradi -> arizachi tasdiqlaydi.
- ✅ `RequestFlowTest.test_second_department_member_can_request_from_it` — Bekzod 2-bo'lim sifatida Media'da ham ishlaydi - Media nomidan ariza yubora oladi, Media sahifasini ko'radi.
- ✅ `RoutesSmokeTest.test_anonymous_redirected_to_login` — Har bir rol bilan har bir sahifa: 500 xato yo'q; kirmagan foydalanuvchi faqat ochiq sahifalarni ko'radi.
- ✅ `RoutesSmokeTest.test_no_server_errors_for_any_role` — Har bir rol bilan har bir sahifa: 500 xato yo'q; kirmagan foydalanuvchi faqat ochiq sahifalarni ko'radi.
- ✅ `SecurityTest.test_admin_cannot_lock_self_out` — Xavfsizlik: sarlavhalar, CSRF, parol tanlashdan himoya, XSS, CSV, yo'l aylanishi.
- ✅ `SecurityTest.test_bruteforce_lockout` — Xavfsizlik: sarlavhalar, CSRF, parol tanlashdan himoya, XSS, CSV, yo'l aylanishi.
- ✅ `SecurityTest.test_cannot_open_others_notifications` — Xavfsizlik: sarlavhalar, CSRF, parol tanlashdan himoya, XSS, CSV, yo'l aylanishi.
- ✅ `SecurityTest.test_csv_formula_injection_neutralised` — Xavfsizlik: sarlavhalar, CSRF, parol tanlashdan himoya, XSS, CSV, yo'l aylanishi.
- ✅ `SecurityTest.test_login_requires_csrf` — Xavfsizlik: sarlavhalar, CSRF, parol tanlashdan himoya, XSS, CSV, yo'l aylanishi.
- ✅ `SecurityTest.test_open_redirect_blocked` — Xavfsizlik: sarlavhalar, CSRF, parol tanlashdan himoya, XSS, CSV, yo'l aylanishi.
- ✅ `SecurityTest.test_password_change_policy` — Xavfsizlik: sarlavhalar, CSRF, parol tanlashdan himoya, XSS, CSV, yo'l aylanishi.
- ✅ `SecurityTest.test_security_headers` — Xavfsizlik: sarlavhalar, CSRF, parol tanlashdan himoya, XSS, CSV, yo'l aylanishi.
- ✅ `SecurityTest.test_static_path_traversal` — Xavfsizlik: sarlavhalar, CSRF, parol tanlashdan himoya, XSS, CSV, yo'l aylanishi.
- ✅ `SecurityTest.test_xss_escaped` — Xavfsizlik: sarlavhalar, CSRF, parol tanlashdan himoya, XSS, CSV, yo'l aylanishi.
- ✅ `TranslationSyncTest.test_defaults_update_custom_kept` — Kodda o'zgargan standart matnlar bazaga yetib boradi; admin tahrirlagani esa saqlanadi.
- ✅ `V2RevenueTest.test_core_ventures_max_three` — v2: ranklar, savdo, tasdiq yo'naltirish, pul, Kengash paneli, venture portfeli, tashkiliy tuzilma.
- ✅ `V2RevenueTest.test_deal_over_discount_goes_to_founder_and_cannot_be_won` — v2: ranklar, savdo, tasdiq yo'naltirish, pul, Kengash paneli, venture portfeli, tashkiliy tuzilma.
- ✅ `V2RevenueTest.test_grant_needs_venture_and_is_not_revenue` — v2: ranklar, savdo, tasdiq yo'naltirish, pul, Kengash paneli, venture portfeli, tashkiliy tuzilma.
- ✅ `V2RevenueTest.test_kpi_and_pay` — v2: ranklar, savdo, tasdiq yo'naltirish, pul, Kengash paneli, venture portfeli, tashkiliy tuzilma.
- ✅ `V2RevenueTest.test_lead_owner_rules` — v2: ranklar, savdo, tasdiq yo'naltirish, pul, Kengash paneli, venture portfeli, tashkiliy tuzilma.
- ✅ `V2RevenueTest.test_menu_by_rank` — v2: ranklar, savdo, tasdiq yo'naltirish, pul, Kengash paneli, venture portfeli, tashkiliy tuzilma.
- ✅ `V2RevenueTest.test_money_request_goes_to_approvals` — v2: ranklar, savdo, tasdiq yo'naltirish, pul, Kengash paneli, venture portfeli, tashkiliy tuzilma.
- ✅ `V2RevenueTest.test_only_founder_edits_prices` — v2: ranklar, savdo, tasdiq yo'naltirish, pul, Kengash paneli, venture portfeli, tashkiliy tuzilma.
- ✅ `V2RevenueTest.test_org_only_founder_edits_and_decisions` — v2: ranklar, savdo, tasdiq yo'naltirish, pul, Kengash paneli, venture portfeli, tashkiliy tuzilma.
- ✅ `V2RevenueTest.test_payment_routing_by_threshold` — v2: ranklar, savdo, tasdiq yo'naltirish, pul, Kengash paneli, venture portfeli, tashkiliy tuzilma.
- ✅ `V2RevenueTest.test_ranks_migrated_and_admin_is_technical` — v2: ranklar, savdo, tasdiq yo'naltirish, pul, Kengash paneli, venture portfeli, tashkiliy tuzilma.
- ✅ `V2RevenueTest.test_signup_requires_ip_consent` — v2: ranklar, savdo, tasdiq yo'naltirish, pul, Kengash paneli, venture portfeli, tashkiliy tuzilma.
- ✅ `V2RevenueTest.test_v2_pages_open` — v2: ranklar, savdo, tasdiq yo'naltirish, pul, Kengash paneli, venture portfeli, tashkiliy tuzilma.
- ✅ `V2RevenueTest.test_v2_reminders_run` — v2: ranklar, savdo, tasdiq yo'naltirish, pul, Kengash paneli, venture portfeli, tashkiliy tuzilma.
