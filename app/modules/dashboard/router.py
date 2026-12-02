from fastapi import APIRouter

from app.modules.auth.dependencies import CurrentUserDep
from app.modules.dashboard.schemas import (
    DashboardSummary,
    ServiceDashboardDetail,
    ServiceDashboardItem,
)
from app.modules.dashboard.service import DashboardServiceDep

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


@router.get("/services", response_model=list[ServiceDashboardItem])
async def get_services_dashboard(
    current_user: CurrentUserDep, service: DashboardServiceDep
) -> list[ServiceDashboardItem]:
    """Список сервисов с текущим статусом, latency и активным инцидентом."""

    return await service.get_services_dashboard(current_user.id)


@router.get("/services/{service_id}", response_model=ServiceDashboardDetail)
async def get_service_detail(
    service_id: int, current_user: CurrentUserDep, service: DashboardServiceDep
) -> ServiceDashboardDetail:
    """Детали сервиса: последние чеки, инциденты, uptime 24ч/7д. Только свой, иначе 404."""

    return await service.get_service_detail(current_user.id, service_id)


@router.get("/summary", response_model=DashboardSummary)
async def get_summary(
    current_user: CurrentUserDep, service: DashboardServiceDep
) -> DashboardSummary:
    """Сводка: количество сервисов по статусам, активные инциденты, uptime 7д."""

    return await service.get_summary(current_user.id)
