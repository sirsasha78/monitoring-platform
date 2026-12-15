from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import redis.asyncio as redis
from fastapi import FastAPI, Response, status
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.core.config import settings
from app.core.dependencies import DBSessionDep
from app.core.rate_limit import init_rate_limiter
from app.modules.auth.handlers import register_auth_exception_handlers
from app.modules.auth.router import router as auth_router
from app.modules.dashboard.router import router as dashboard_router
from app.modules.incidents.handlers import register_incidents_exception_handlers
from app.modules.incidents.router import router as incidents_router
from app.modules.monitoring.handlers import register_monitoring_exception_handlers
from app.modules.monitoring.router import router as monitoring_router


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    redis_conn = redis.from_url(settings.redis_url, encoding="utf-8", decode_responses=True)
    init_rate_limiter(redis_conn)
    yield
    await redis_conn.aclose()


app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
    description="Платформа для мониторинга статуса внешних сервисов",
    lifespan=lifespan,
)


app.include_router(auth_router)
app.include_router(monitoring_router)
app.include_router(incidents_router)
app.include_router(dashboard_router)

register_auth_exception_handlers(app)
register_monitoring_exception_handlers(app)
register_incidents_exception_handlers(app)


@app.get("/health")
async def healthcheck() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/ready")
async def readiness(session: DBSessionDep) -> Response:
    try:
        await session.execute(text("SELECT 1"))
    except Exception:
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"status": "not ready", "database": "unreachable"},
        )

    return JSONResponse(content={"status": "ready", "database": "ok"})
