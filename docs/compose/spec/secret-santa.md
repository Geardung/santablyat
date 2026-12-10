---
feature: secret-santa
status: delivered
updated: 2026-02-14
branch: feat/secret-santa
commits:
---

# Тайный Санта — веб-приложение

## Report

**What was built** — Сайт обмена подарками «Тайный Санта» на FastAPI + SQLite:
регистрация с персональным токеном-ссылкой, подтверждение бюджета 1000 ₽,
анкета «о себе» и общие пожелания. После даты вскрытия (авторассадка-деранж,
никто не дарит себе) личная страница показывает карточку получателя и две
анонимные переписки: outgoing — с получателем, incoming — со своим Сантой.
Есть админка `/_admin` с датой вскрытия, Aiogram-бот с привязкой Telegram и
уведомлениями, TMA-страница `/tma/{token}`. Визуал — editorial-минимализм
(Playfair Display + Inter, акцент #B4232D), иконки только SVG, без эмодзи.
Docker Compose: app + Caddy (`santa.tedeshi.ru`, `adminer.santa.tedeshi.ru`)
+ Adminer; миграции Alembic при старте.

**Verification** — `uv run pytest -q` → 15 passed (лотерея, регистрация,
вскрытие, две ветки сообщений, админка, TZ, TMA 404). `docker compose config`
→ ok. `uv run alembic upgrade head` → ok. Smoke: `/healthz`, `/`, `/register` → 200.

**Journey log**
1. Aiogram 3.34 не импортируется на CPython 3.12.0 (`unhashable FailFast`) —
   проект пришлось пинить на 3.12.15.
2. `/{token}` как catch-all съедал `/_admin` и `/healthz` — литеральные роуты
   нужно регистрировать до личных.
3. SQLAlchemy SQLite `DateTime` молча срезает tzinfo — дату надо приводить к
   наивному UTC при записи, иначе вскрытие «уезжает».
4. Участник живёт в двух парах (как даритель и как получатель) — одна ветка
   сообщений на пару оказалась неверной моделью, развели на outgoing/incoming.
5. `str.isdigit()` принимает не-ASCII «цифры», а `int()` на них падает.

## [S1] Problem

Нужен сайт для обмена подарками «Тайный Санта» с бюджетом 1000 ₽. Участники
регистрируются по одной ссылке, оставляют рассказ о себе и общие пожелания
(без конкретных покупок), подтверждают знание бюджета. После заданной даты
личная страница «преображается»: появляются данные того, кому нужно дарить
подарок. Между парой работает анонимная переписка (в обе стороны) — например,
уточнить аллергию. Интерфейс — русский, визуально минимализм/editorial, без
эмодзи, иконки только SVG. Данные — SQLite. Развёртывание — Docker Compose за
Caddy на `santa.tedeshi.ru`, БД доступна через Adminer на
`adminer.santa.tedeshi.ru`.

## [S2] Design

### Стек

- Python 3.12, FastAPI, Jinja2 SSR, SQLAlchemy 2 + Alembic, SQLite (файл на volume)
- Aiogram 3 — Telegram-бот уведомлений и привязки аккаунта
- Telegram Mini App: страница `/tma/{token}` поверх официального `telegram-web-app.js`
  (платформа TMA / tma.js); те же JSON API, что и у сайта
- Docker Compose: `app`, `caddy`, `adminer`; Caddy — TLS и маршрутизация

### Визуальное направление (design pass)

- **Style anchor**: editorial-журнал / швейцарский минимализм (Kinfolk, ранний Stripe Docs) — тонкие линии, крупная типографика, воздух.
- **Palette**: фон `#FAFAFA`, ink `#141414`, muted `#6B6B6B`, hairline `#E6E6E6`, акцент `#B4232D` (глубокий праздничный красный).
- **Typography**: display — `Playfair Display` (кириллица), body/UI — `Inter`. Шкала: hero 56/1.05, h1 40, h2 28, body 17/1.6, meta 13.
- **Layout**: одна колонка `max-width: 720px`, поля 24px, ритм 8px, плотность низкая. Тонкие hairline-разделители. Формы — крупные поля, без рамок-«коробок».
- **Signature moments**: (1) hero-строка с крупным засечным заголовком и одним красным акцентным словом; (2) «преображение» личной страницы после даты — блок получателя проявляется на месте заглушки.
- **Иконки**: только inline SVG (подарок, часы, снежинка-точка, конверт). Эмодзи запрещены.

### Публичный поток

1. **Landing `/`** — что это, правила (подарок ~1000 ₽), дата вскрытия, кнопка «Участвовать».
2. **Регистрация `/register`** (POST) — поля:
   - `name` — имя/ник (строка, 2–64)
   - `about` — подробно о себе (textarea, 10–2000)
   - `wishes` — общие пожелания без конкретных покупок (textarea, 0–2000)
   - `budget_confirmed` — обязательный чекбокс «Знаю, что дарим подарок примерно на 1000 ₽»
   - `contact` — опционально, числовой Telegram ID
3. После успешной регистрации — страница **«Вы зарегистрированы»**:
   - персональная ссылка `https://santa.tedeshi.ru/<token>`
   - дата, когда появятся данные человека, которому дарите
   - краткая инструкция и deep-link в Telegram-бот с этим токеном
4. **Личная страница `/{token}`** — единственный вход (без паролей; токен = секрет):
   - **до даты**: профиль (можно править), статус, дата вскрытия, ссылка, кнопка «Открыть TMA»
   - **после даты**: карточка получателя (имя, о себе, пожелания) + две ветки сообщений
   - 404 для неизвестного токена

### Авторассадка и вскрытие

- Пары: `pair(giver_id, recipient_id)`, никто не дарит себе (деранж).
- Алгоритм: циклический сдвиг по перемешанному списку (O(n), гарантия без фикс. точек при n≥2).
- **Момент присвоения**: лениво, при первом обращении к `/{token}` в момент `now >= reveal_at`, если пары ещё не построены. Конкурентность: `BEGIN IMMEDIATE` + in-process lock.
- `reveal_at` — единственная глобальная настройка (таблица `settings`), задаётся через env `REVEAL_AT` при первом запуске или админ-страницей `/_admin` (доступ по `ADMIN_TOKEN`).

### Анонимная переписка

- Две ветки на участника:
  1. **outgoing** — пара, где он даритель: видит карточку получателя, пишет ему как «Санта».
  2. **incoming** — пара, где он получатель: пишет своему Санте, не зная, кто он.
- Каждая ветка привязана к своей паре `pair(giver_id → recipient_id)`.
- Роли в ленте: «Вы» / «Получатель» (в outgoing) и «Вы» / «Санта» (в incoming).
- Реквизиты: `POST /{token}/messages` c `thread=outgoing|incoming`, JSON-аналог для TMA.
- Оповещение: бот шлёт уведомление адресату, если привязан Telegram.

### Telegram

- **Бот (Aiogram)**: `/start <token>` — привязка `telegram_id` к пользователю; `/help`; уведомления «новое сообщение».
- **TMA**: мини-приложение поверх тех же данных (профиль, получатель, сообщения). Открывается кнопкой с сайта.

### HTTP-поверхность

| Метод | Путь | Что делает |
|---|---|---|
| GET | `/` | Landing |
| GET/POST | `/register` | Форма регистрации |
| GET | `/{token}` | Личная страница (до/после вскрытия) |
| POST | `/{token}/update` | Сохранить профиль |
| POST | `/{token}/messages` | Отправить анонимное сообщение |
| GET | `/tma/{token}` | HTML TMA-оболочка |
| GET | `/api/me/{token}` | JSON для TMA |
| POST | `/api/messages/{token}` | JSON отправки сообщения |
| GET/POST | `/_admin` | reveal_at, статистика (по `ADMIN_TOKEN`) |
| GET | `/static/*` | CSS/SVG |
| GET | `/healthz` | healthcheck |

### Данные (SQLite)

```
settings(id PK, reveal_at DATETIME /* наивный UTC */, budget_rub INT default 1000)
users(id PK, token TEXT UNIQUE /* 12 символов */, name, about, wishes,
      budget_confirmed INT, telegram_id INT NULL, created_at, updated_at)
pairs(id PK, giver_id FK users, recipient_id FK users UNIQUE(giver_id),
      created_at)
messages(id PK, pair_id FK pairs, sender_id FK users, body TEXT,
         created_at, read_at NULL)
```

`reveal_at` хранится как UTC без tzinfo; входящие ISO 8601 смещения
конвертируются при записи (`app/config.parse_reveal_at`).

Индексы: `users.token`, `pairs.giver_id`, `pairs.recipient_id`, `messages.pair_id`.

### Ошибки и границы

- Неизвестный токен → 404.
- Регистрация без `budget_confirmed` → 400 с текстом ошибки в форме.
- Отправка сообщения до вскрытия → 403.
- Отправка от пользователя без пары (после вскрытия) → 409.
- Пустое/слишком длинное сообщение → 400.
- `reveal_at` в прошлом при первом запуске → лотерея срабатывает сразу.

### Инфраструктура

- `Dockerfile`: python:3.12-slim, `uv sync --frozen`, `alembic upgrade head` + uvicorn.
- `docker-compose.yml`:
  - `app` — порт 8000, volume `./data:/data` для SQLite, env `DATABASE_URL`, `REVEAL_AT`, `ADMIN_TOKEN`, `TELEGRAM_BOT_TOKEN`, `BASE_URL`
  - `caddy` — `santa.tedeshi.ru` → `app:8000`, `adminer.santa.tedeshi.ru` → `adminer:8080`, авто-TLS
  - `adminer` — официальный образ, только по поддомену, видит volume `/data`
  - `bot` — профиль `tg`, опционально
- Healthcheck `/healthz` у app.

### Совместимость данных и миграции

Прод уже выкатывается, поэтому схема БД меняется **только** новой ревизией
Alembic. Запрещено `create_all` как способ «навести порядок».

**Чек-лист перед релизом (прогонять минимум дважды):**
1. `uv run python -m app.services.migrations verify 3` — текущая ревизия == head.
2. `uv run pytest tests/test_migrations.py -q` — fresh, idempotent ×3, legacy stamp, backup, downgrade/upgrade.
3. `uv run pytest -q` — полный набор.
4. На копии продовой `data/santablyat.db`: `python -m app.services.migrations upgrade`,
   затем сверить COUNT(users)/COUNT(messages) до и после.

**Гарантии `run_migrations`:**
- бэкап `*.pre-upgrade.bak` перед первым upgrade существующего файла;
- legacy-базы без `alembic_version` со всеми baseline-таблицами получают stamp `0001_initial`;
- после upgrade счётчики строк не уменьшаются (иначе RuntimeError);
- `verify_against_head` выполняется дважды.

**Правила новых ревизий:**
- только аддитивные изменения (новая колонка nullable / default, новая таблица);
- rename через batch_alter_table на SQLite;
- `downgrade()` обязателен, но на проде не вызываем поверх живых данных;
- токены, уже выданные пользователям, не перевыпускаем и не чистим.

### Тестовые границы

- Юнит: деранж-лотерея (n=2..50, никто себе, все заняты), валидация форм, парсинг дат.
- Интеграция (httpx + temp SQLite): регистрация → страница до вскрытия → вскрытие → карточка → сообщение → ответ; админка; TMA 404.

## [S3] Out of Scope

- Мульти-ивенты и повторные розыгрыши (один «сезон» на инстанс).
- Оплата, доставка, списки конкретных товаров.
- Роли/права кроме одноразового `ADMIN_TOKEN`.
- Email-уведомления, соцсети, OAuth.
- Мобильные нативные приложения (только TMA).
- Горизонтальное масштабирование (один процесс, один SQLite-файл).

## Tasks

- [x] T1: Workspace: git, ветка, uv-проект, зависимости — acceptance: `uv sync` проходит, проект импортируется (covers: S2)
- [x] T2: Spec — acceptance: документ согласован и покрывает S1–S2 (covers: S1, S2)
- [x] T3: Ядро: config, SQLAlchemy-модели, Alembic, создание БД — acceptance: `alembic upgrade head` создаёт таблицы (covers: S2)
- [x] T4: Регистрация и токены: формы, генерация ссылок, страница «после регистрации» — acceptance: POST /register создаёт пользователя и отдаёт ссылку + дату (covers: S2)
- [x] T5: Личные страницы + лотерея + вскрытие: `/{token}` до/после, авторассадка-деранж — acceptance: после reveal_at видна карточка получателя, себе никто не дарит (covers: S2)
- [x] T6: Анонимные сообщения: ветка на пару, обе роли — acceptance: обе стороны пишут и видят ответ, роли скрыты (covers: S2)
- [x] T7: Editorial UI: вёрстка, шрифты, SVG-иконки, состояния до/после — acceptance: нет эмодзи, страницы читаются, акцент один (covers: S2)
- [x] T8: Telegram-бот (Aiogram) + TMA — acceptance: /start с токеном привязывает аккаунт, TMA показывает профиль/получателя/чат (covers: S2)
- [x] T9: Docker Compose: app + Caddy (santa.tedeshi.ru) + Adminer — acceptance: `docker compose config` валиден, описаны домены и volume (covers: S2)
- [x] T10: Verify: автотесты лотерея/регистрация/сообщения, smoke запуска — acceptance: тесты зелёные, `/healthz` отвечает (covers: S2)
- [x] T11: Review и финализация spec — acceptance: критичные замечания закрыты, status: delivered (covers: S1, S2)
