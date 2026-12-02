from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.monitoring.enums import CheckStatus
from app.modules.monitoring.models import CheckResult, Service


class DashboardRepository:
    """Класс репозитория для Dashboard."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_uptime_percent(self, service_id: int, since: datetime) -> float | None:
        """Uptime % сервиса за период. None если чеков не было."""

        base_where = (CheckResult.service_id == service_id, CheckResult.checked_at >= since)
        total = await self._session.scalar(
            select(func.count()).select_from(CheckResult).where(*base_where)
        )
        if not total:
            return None

        up = await self._session.scalar(
            select(func.count())
            .select_from(CheckResult)
            .where(*base_where, CheckResult.status == CheckStatus.UP)
        )

        return (up or 0) / total * 100

    async def get_user_uptime_percent(self, user_id: int, since: datetime) -> float | None:
        """Uptime % по всем сервисам пользователя за период. None если чеков нет."""

        base_where = (Service.user_id == user_id, CheckResult.checked_at >= since)
        total = await self._session.scalar(
            select(func.count())
            .select_from(CheckResult)
            .join(Service, CheckResult.service_id == Service.id)
            .where(*base_where)
        )
        if not total:
            return None

        up = await self._session.scalar(
            select(func.count())
            .select_from(CheckResult)
            .join(Service, CheckResult.service_id == Service.id)
            .where(*base_where, CheckResult.status == CheckStatus.UP)
        )

        return (up or 0) / total * 100
