# ============================================================
# Stage 1: builder — собираем зависимости через uv
# ============================================================
FROM python:3.14-slim AS builder

# uv — быстрый пакетный менеджер. Берём официальный бинарник.
COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /usr/local/bin/

# UV_COMPILE_BYTECODE=1 — компилировать .pyc при установке (быстрее старт)
# UV_LINK_MODE=copy — не использовать hardlink (иначе в Docker-образе копии,
#   а не ссылки — безопаснее для многоступенчатой сборки)
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy

WORKDIR /app

# Сначала копируем ТОЛЬКО манифесты зависимостей.
# Это критично для кеша Docker: если код меняется, а зависимости — нет,
# слой с `uv sync` берётся из кеша (не пересобирается).
COPY pyproject.toml uv.lock ./

# --frozen — строго по uv.lock (никаких разрешений зависимостей)
# --no-dev — без dev-зависимостей (ruff, mypy, pytest не нужны в проде)
# --no-install-project — не ставим сам проект как пакет, только зависимости
RUN uv sync --frozen --no-dev --no-install-project

# ============================================================
# Stage 2: runtime — финальный образ
# ============================================================
FROM python:3.14-slim AS runtime

# Непривилегированный пользователь. Если контейнер скомпрометируют,
# атакующий не получит root.
RUN groupadd --system --gid 1000 app && \
    useradd --system --uid 1000 --gid app --create-home app

WORKDIR /app

# Копируем venv из builder. Только он, не весь /app — меньше образ.
COPY --from=builder --chown=app:app /app/.venv /app/.venv

# Копируем код проекта. --chown — чтобы пользователь app мог читать.
COPY --chown=app:app app ./app
COPY --chown=app:app migrations ./migrations
COPY --chown=app:app alembic.ini ./

# PATH — чтобы `uvicorn`, `alembic`, `python` брались из venv без активации
ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

USER app

EXPOSE 8000

# CMD — дефолт для api. Воркеры переопределят command в compose.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]