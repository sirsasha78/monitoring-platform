import asyncio

from app.core.database import SessionLocal
from app.models import *  # noqa: F403  ← ОБЯЗАТЕЛЬНО, регистрация всех моделей
from app.modules.monitoring.repository import CheckResultRepository


async def main() -> None:
    async with SessionLocal() as session:
        repo = CheckResultRepository(session)
        print("empty:", await repo.get_last_latencies_by_service_ids([]))
        print("missing:", await repo.get_last_latencies_by_service_ids([999999]))


if __name__ == "__main__":
    asyncio.run(main())
