import time
import uuid
from collections.abc import Awaitable, Callable
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from redis.asyncio import Redis

_RATE_LIMIT_SCRIPT = """
local key = KEYS[1]
local now_ms = tonumber(ARGV[1])
local window_ms = tonumber(ARGV[2])
local max_requests = tonumber(ARGV[3])
local member = ARGV[4]

local window_start_ms = now_ms - window_ms

redis.call('ZREMRANGEBYSCORE', key, 0, window_start_ms)
local current_count = redis.call('ZCARD', key)

if current_count >= max_requests then
    return 1
end

redis.call('ZADD', key, now_ms, member)
redis.call('PEXPIRE', key, window_ms)

return 0
"""


class RateLimiter:
    """Sliding-window rate limiter на Redis sorted set."""

    def __init__(self, redis: Redis) -> None:
        """Инициализирует лимитер и регистрирует Lua-скрипт в Redis."""

        self._redis = redis
        self._script = redis.register_script(_RATE_LIMIT_SCRIPT)

    async def is_limited(
        self, ip_address: str, endpoint: str, max_requests: int, window_seconds: int
    ) -> bool:
        """Проверяет, превышен ли лимит для данного IP и эндпоинта."""

        key = f"rate_limiter:{endpoint}:{ip_address}"
        now_ms = int(time.time() * 1000)
        window_ms = window_seconds * 1000
        member = f"{now_ms}-{uuid.uuid4().hex}"

        result: int = await self._script(
            keys=[key],
            args=[now_ms, window_ms, max_requests, member],
        )

        return result == 1


_redis_client: Redis | None = None
_rate_limiter: RateLimiter | None = None


def init_rate_limiter(redis: Redis) -> None:
    """Инициализирует глобальный экземпляр ``RateLimiter``."""

    global _redis_client, _rate_limiter
    _redis_client = redis
    _rate_limiter = RateLimiter(redis)


def get_rate_limiter() -> RateLimiter:
    """Возвращает глобальный экземпляр ``RateLimiter``."""

    if _rate_limiter is None:
        raise RuntimeError("RateLimiter не инициализирован. Вызови init_rate_limiter в lifespan.")

    return _rate_limiter


def rate_limiter_factory(
    endpoint: str, max_requests: int, window_seconds: int
) -> Callable[..., Awaitable[None]]:
    """Создаёт FastAPI-зависимость для ограничения запросов."""

    async def dependency(
        request: Request,
        rate_limiter: Annotated[RateLimiter, Depends(get_rate_limiter)],
    ) -> None:
        ip_address = request.client.host if request.client else "unknown"

        limited = await rate_limiter.is_limited(
            ip_address, endpoint, max_requests, window_seconds
        )

        if limited:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Превышено количество запросов. Повторите позже.",
            )

    return dependency


def reset_rate_limiter() -> None:
    """Сбрасывает глобальное состояние лимитера. Используется в тестах."""

    global _redis_client, _rate_limiter
    _redis_client = None
    _rate_limiter = None
