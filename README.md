# Monitoring Platform

[![CI](https://github.com/sirsasha78/monitoring-platform/actions/workflows/ci.yml/badge.svg)](https://github.com/sirsasha78/monitoring-platform/actions/workflows/ci.yml)

Платформа для мониторинга внешних сервисов: проверяет доступность HTTP-эндпоинтов
по расписанию, отслеживает инциденты (падение / восстановление), отправляет
email-уведомления и показывает дашборд с uptime и активными инцидентами.

**Стек:** Python 3.14 · FastAPI · SQLAlchemy 2.0 (async) · PostgreSQL 18 · Redis 7 ·
RabbitMQ 4 · Alembic · Pydantic v2 · Resend · Jinja2 · uv · pytest · ruff · mypy (strict)

---

## Features

- **Аутентификация** — регистрация, логин по OAuth2 Password Flow, JWT (HS256),
  bcrypt-хеширование, `GET /me`. Защита от user enumeration (одинаковый ответ для
  «нет пользователя» и «неверный пароль») и от timing-атак (dummy-hash).
- **Refresh-токены** — ротация с reuse detection: при повторном использовании
  старого refresh-токена отзываются все активные токены пользователя.
  Хранение в БД (SHA-256 хеш), opaque-токены.
- **Мониторинг сервисов** — CRUD с IDOR-защитой (чужой сервис → 404), PATCH-семантика
  (обновляются только переданные поля).
- **HTTP-проверки** — `GET`/`POST`/`HEAD`, таймауты, измерение latency, классификация
  ошибок (`timeout`, `connection_error`, `http_error`, `ssl_error`, `dns_error`).
- **Планировщик** — проверка сервисов по индивидуальному интервалу, `NULLS FIRST` для
  новых сервисов, Redis-lock (один экземпляр), heartbeat для продления TTL, graceful
  shutdown по SIGTERM/SIGINT.
- **Инциденты** — state machine: открытие по N фейлам подряд, закрытие по M успехам
  подряд + минимальная длительность (защита от флаппинга).
- **Уведомления** — email через Resend, RabbitMQ + outbox pattern (at-least-once),
  дедупликация, отдельный worker.
- **Дашборд** — список сервисов со статусом/latency/активным инцидентом, детали с
  историей чеков и uptime за 24ч/7д, сводка по пользователю.
- **Качество** — 96 тестов (unit + integration), mutation-testing на ключевых сценариях,
  mypy strict, ruff.

---

## Architecture

Модульный монолит: один деплой (FastAPI + три воркера), одна БД, модули с явными
границами. RabbitMQ используется только для асинхронной доставки уведомлений,
не как «деление на сервисы». Подробнее — в [ADR-0001](docs/adr/0001-modular-monolith.md).

```mermaid
flowchart TB
    Client[Client] -->|HTTP| API["FastAPI<br/>/auth /services /incidents /dashboard"]
    API --> DB[(PostgreSQL)]
    API --> Redis[(Redis)]

    Scheduler["Scheduler worker<br/>(Redis lock + heartbeat)"]
    Scheduler -->|HTTP checks| External[External services]
    Scheduler --> DB
    Scheduler --> Redis
    Scheduler -->|atomic write| Outbox[(outbox_messages)]

    Publisher["Outbox Publisher worker"]
    Publisher -->|read outbox| DB
    Publisher -->|publish| RMQ[(RabbitMQ)]
    Publisher --> Redis

    Notifier["Notification Worker"]
    Notifier -->|consume| RMQ
    Notifier -->|Resend API| Email[Email]
    Notifier --> DB
    Notifier --> Redis
```

**E2E-путь инцидента:**

```mermaid
sequenceDiagram
    participant S as Scheduler
    participant C as Checker
    participant DB as PostgreSQL
    participant P as Publisher
    participant MQ as RabbitMQ
    participant W as Notifier
    participant R as Resend

    S->>C: check(service)
    C->>C: HTTP request (timeout, latency)
    C->>DB: INSERT check_result
    C->>DB: UPDATE service.current_status
    S->>DB: process_check → INSERT incident (if threshold)
    S->>DB: INSERT outbox_message (same transaction)
    P->>DB: SELECT unpublished
    P->>MQ: publish incident.opened
    P->>DB: UPDATE outbox.published_at
    W->>MQ: consume
    W->>DB: SELECT incident + user (idempotency check)
    W->>R: send email (via asyncio.to_thread)
    W->>DB: INSERT notification(SENT)
    W->>MQ: ack
```

---

## Quick Start

### Run with Docker (рекомендуется)

**Требования:** Docker + Docker Compose. Больше ничего.

```bash
git clone https://github.com/sirsasha78/monitoring-platform.git
cd monitoring-platform
cp .env.example .env
# Отредактируй .env:
#   JWT_SECRET — сгенерируй: openssl rand -hex 32
#   POSTGRES_PASSWORD, RABBITMQ_PASSWORD — любые надёжные пароли
#   RESEND_API_KEY — опционально: без него email не отправляется, остальное работает

docker compose -f docker-compose.app.yml up -d --build
```

**Что поднимется:** Postgres, Redis, RabbitMQ, API, scheduler, outbox publisher,
notification worker. Миграции применятся автоматически (сервис `migrate`).

**Проверка:**
- Swagger: http://localhost:8000/docs
- Health: http://localhost:8000/health → `{"status":"ok"}`
- RabbitMQ UI: http://localhost:15672 (логин/пароль из `.env`)

**E2E-проверка (5 минут):**
1. Swagger → `POST /auth/register` (email, username, password), затем `POST /auth/login` →
   скопируй `access_token` → кнопка **Authorize** → вставь токен.
2. `POST /services` с URL `https://httpstat.us/500`, `interval_seconds=30`,
   `failure_threshold=2`.
3. Подожди 1–2 минуты — scheduler проверит, откроется инцидент, придёт email
   (если `RESEND_API_KEY` задан, а email пользователя verified в Resend).
4. `GET /dashboard/services` — сервис со статусом `down` и `active_incident`.

**Остановить:** `docker compose -f docker-compose.app.yml down` (данные в volumes).
**Удалить всё:** `docker compose -f docker-compose.app.yml down -v`.

### Run in dev mode (локально)

**Требования:** Docker (для инфраструктуры), [uv](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/sirsasha78/monitoring-platform.git
cd monitoring-platform
uv sync
cp .env.example .env
# Заполни .env (как выше). В dev POSTGRES_PORT=9911 (проброс наружу).

docker compose up -d                      # только Postgres, Redis, RabbitMQ
uv run alembic upgrade head
docker compose exec postgres psql -U app -d postgres -c "CREATE DATABASE monitoring_test;"

uv run uvicorn app.main:app --reload
```

Воркеры (в отдельных терминалах):

```bash
uv run python -m app.workers.scheduler
uv run python -m app.workers.outbox_publisher
uv run python -m app.workers.notification_worker
```

---

## Tests

```bash
uv run pytest -v
```

**96 тестов:** 25 auth + 14 services + 15 monitoring (checker, scheduler, run_check,
run_iteration) + 19 incidents (state machine + router) + 4 notifications (outbox +
publisher) + 6 dashboard + 7 security + 1 health.

```bash
uv run mypy app/
uv run ruff check .
```

Для тестов нужна БД `monitoring_test` — `conftest.py` сам создаёт схему
(`drop_all` + `create_all`). Для тестов с RabbitMQ используются моки
(`AsyncMock`, `httpx.MockTransport`).

---

## Project Structure

```
app/
├── core/                 # config, database, security, dependencies, exceptions, pagination
├── modules/
│   ├── auth/             # User, JWT, /auth/*
│   ├── monitoring/       # Service, CheckResult, checker, /services/*
│   ├── incidents/        # Incident, state machine, /incidents/*
│   ├── notifications/    # outbox, RMQ, Resend, templates
│   └── dashboard/        # aggregation, /dashboard/*
├── workers/              # scheduler, outbox_publisher, notification_worker
├── api/v1/               # router aggregation
├── models.py             # registry for Alembic (all models)
└── main.py

migrations/               # Alembic
tests/                    # unit + integration (зеркалит app/)
docs/adr/                 # Architecture Decision Records
scripts/                  # smoke-скрипты (dev-only)
```

---

## Architecture Decision Records

| # | Решение |
|---|---|
| [0001](docs/adr/0001-modular-monolith.md) | Модульный монолит вместо микросервисов |
| [0002](docs/adr/0002-commit-in-service-layer.md) | `commit` в сервисном слое, не в репозитории |
| [0003](docs/adr/0003-outbox-pattern.md) | Outbox pattern для гарантии доставки уведомлений |
| [0004](docs/adr/0004-redis-lock-heartbeat.md) | Heartbeat для Redis lock в воркерах |
| [0005](docs/adr/0005-is-active-as-pause.md) | `is_active` как пауза, не soft delete |

---

## Roadmap

- [x] Auth (JWT, bcrypt, IDOR protection)
- [x] Monitoring CRUD + HTTP checker
- [x] Scheduler (Redis lock + heartbeat)
- [x] Incidents (state machine, MIN_DURATION)
- [x] Notifications (outbox + RabbitMQ + Resend)
- [x] Dashboard (aggregation, uptime)
- [x] 96 tests (unit + integration), mutation testing
- [x] Docker Compose for full stack
- [x] CI (GitHub Actions: ruff + mypy + pytest)
- [x] Rate limiting on `/auth/login`, `/auth/register`, `POST /services`
- [x] Refresh tokens (rotation + reuse detection)
- [ ] Deploy (live URL)
- [ ] Prometheus metrics + Grafana