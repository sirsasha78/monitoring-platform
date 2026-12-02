from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import DBSessionDep
from app.modules.dashboard.repository import DashboardRepository
from app.modules.dashboard.schemas import (
    CheckResultBrief,
    DashboardSummary,
    IncidentBrief,
    ServiceDashboardDetail,
    ServiceDashboardItem,
)
from app.modules.incidents.repository import IncidentRepository
from app.modules.incidents.schemas import IncidentRead
from app.modules.monitoring.enums import CheckStatus
from app.modules.monitoring.repository import CheckResultRepository, ServiceRepository
from app.modules.monitoring.service import MonitoringService


class DashboardService:
    """Класс сервиса для Dashboard."""

    def __init__(self, session: AsyncSession) -> None:
        self._service_repo = ServiceRepository(session)
        self._incident_repo = IncidentRepository(session)
        self._check_repo = CheckResultRepository(session)
        self._dash_repo = DashboardRepository(session)
        self._monitoring = MonitoringService(session)

    async def get_services_dashboard(self, user_id: int) -> list[ServiceDashboardItem]:
        """
        Возвращает сводные данные по сервисам пользователя для дашборда: статусы, задержки
        и активные инциденты.
        """

        services = await self._service_repo.list_by_user_id(user_id)
        if not services:
            return []

        ids = [s.id for s in services]

        latencies = await self._check_repo.get_last_latencies_by_service_ids(ids)
        open_incidents = await self._incident_repo.get_open_by_service_ids(ids)
        incidents_by_service = {i.service_id: i for i in open_incidents}

        return [
            ServiceDashboardItem(
                id=s.id,
                name=s.name,
                url=s.url,
                current_status=s.current_status,
                last_check_at=s.last_check_at,
                last_latency_ms=latencies.get(s.id),
                is_active=s.is_active,
                active_incident=IncidentBrief.model_validate(incidents_by_service[s.id])
                if s.id in incidents_by_service
                else None,
            )
            for s in services
        ]

    async def get_service_detail(self, user_id: int, service_id: int) -> ServiceDashboardDetail:
        """
        Возвращает детальную сводку по сервису: последние проверки, инциденты
        и аптайм за 24 часа и 7 дней.
        """

        service = await self._monitoring.get_for_user(user_id, service_id)
        now = datetime.now(UTC)

        checks = await self._check_repo.list_recent(service_id, limit=50)
        incidents = await self._incident_repo.list_by_service_id(service_id, limit=20)
        uptime_24h = await self._dash_repo.get_uptime_percent(
            service_id, now - timedelta(hours=24)
        )
        uptime_7d = await self._dash_repo.get_uptime_percent(service_id, now - timedelta(days=7))
        last_latency = checks[0].latency_ms if checks else None

        return ServiceDashboardDetail(
            service=ServiceDashboardItem(
                id=service.id,
                name=service.name,
                url=service.url,
                current_status=service.current_status,
                last_check_at=service.last_check_at,
                last_latency_ms=last_latency,
                is_active=service.is_active,
                active_incident=None,
            ),
            last_checks=[CheckResultBrief.model_validate(c) for c in checks],
            recent_incidents=[IncidentRead.model_validate(i) for i in incidents],
            uptime_24h_percent=uptime_24h,
            uptime_7d_percent=uptime_7d,
        )

    async def get_summary(self, user_id: int) -> DashboardSummary:
        """
        Возвращает сводку дашборда пользователя: количество сервисов по статусам,
        активные инциденты и аптайм за 7 дней.
        """

        services = await self._service_repo.list_by_user_id(user_id)
        ids = [s.id for s in services]

        open_incidents = await self._incident_repo.get_open_by_service_ids(ids)
        uptime_7d = await self._dash_repo.get_user_uptime_percent(
            user_id, datetime.now(UTC) - timedelta(days=7)
        )

        return DashboardSummary(
            total_services=len(services),
            up_count=sum(1 for s in services if s.current_status == CheckStatus.UP),
            down_count=sum(1 for s in services if s.current_status == CheckStatus.DOWN),
            unknown_count=sum(1 for s in services if s.current_status == CheckStatus.UNKNOWN),
            active_incidents_count=len(open_incidents),
            uptime_7d_percent=uptime_7d,
        )


def get_dashboard_service(session: DBSessionDep) -> DashboardService:
    """Создаёт DashboardService с переданной сессией."""

    return DashboardService(session)


DashboardServiceDep = Annotated[DashboardService, Depends(get_dashboard_service)]
