# Как работать над M Company OS

## Запуск
Нужен только Python 3.10+, внешних зависимостей нет.

```bash
git clone <repo-url>
cd m-company-os
cp .env.example .env   # настройки окружения
python3 run.py            # http://localhost:8000, все демо-пароли: demo1234
```

База (`data/mos.sqlite3`) создаётся и заполняется демо-данными при первом запуске.
Сбросить демо-данные: `python3 run.py seed --reset`. Отдел по поддомену локально: `http://localhost:8000/?d=media`.

## Тесты
```bash
python3 -m unittest tests.test_permissions -v   # права, безопасность, заявки, SSO, календарь, мессенджер, посещаемость, регистрация
python3 -m tests.test_permissions               # обновляет docs/PERMISSION_TEST.md
```
Тесты запускаются в GitHub Actions на каждый push и pull request (Python 3.10–3.13).

## Где что лежит
| Файл | Что внутри |
|---|---|
| `app/perms.py` | **Все** правила доступа. Новое правило — только здесь, и обязательно тест |
| `app/db.py` | Схема БД (SQLite), `audit()` — запись в журнал аудита |
| `app/web.py` | Роутинг, сессии, CSRF, поддомены, заголовки безопасности |
| `app/views_core.py` | Вход, главная, отделы, сотрудники, профиль |
| `app/views_work.py` | Заявки между отделами, задачи, учёт времени, проекты, отчёты |
| `app/views_apps.py`, `app/sso.py` | Системы отделов (портал) и единый вход (SSO) |
| `app/views_admin.py` | Аудит, переводы, настройки |
| `app/views_calendar.py` | Календарь: важные даты, заметки и поручения |
| `app/views_messenger.py` | Мессенджер: отзывы о сотрудниках руководителю, сообщения, SOS основателю |
| `app/views_register.py` | Регистрация: заявка, одобрение админом или руководителем отдела, защита от ботов |
| `app/views_seo.py` | robots.txt, sitemap.xml, security.txt |
| `app/config.py`, `.env.example` | Настройки окружения (.env): сервер, безопасность, регистрация, SEO |
| `app/security.py` | Политика паролей, подписи, ограничение частоты запросов |
| `app/strings.py` | Тексты интерфейса uz / ru / en |
| `app/seed.py` | Демо-данные |
| `static/` | `style.css`, `app.js`, логотипы отделов |
| `deploy/` | nginx, systemd, `setup.sh`, ежедневный бэкап |

## Правила
1. Работаем в ветках: `feature/<кратко>` или `fix/<кратко>` → pull request в `main`. Прямой push в `main` не делаем.
2. Любая проверка прав — на сервере через `app/perms.py` + `require(...)`. Скрыть кнопку в HTML недостаточно.
3. Любое изменение данных пишем в аудит: `db.audit(actor_id, "Entity", id, before, after)`.
4. SQL — только с параметрами (`?`), никаких f-строк со значениями от пользователя.
5. В HTML всё выводим через `esc(...)`. Инлайн-JS запрещён политикой CSP — скрипты только в `static/app.js`.
6. Новый текст интерфейса — ключ в `app/strings.py` сразу на трёх языках.
7. В репозиторий не коммитим: `data/`, `.env`, ключи, SSO-секреты, дампы БД.

## Документация
- `docs/ADMIN_QOLLANMA.md` — инструкция администратора (узб.)
- `docs/SSO_ULASH.md` — подключение системы отдела (Falco OS) через SSO
- `docs/PERMISSION_TEST.md` — отчёт: что видит каждая роль на каждом экране
