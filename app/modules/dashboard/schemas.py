from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.modules.incidents.schemas import IncidentRead
from app.modules.monitoring.enums import CheckStatus, ErrorType


class IncidentBrief(BaseModel):
    """Краткая информация об инциденте для дашборда (только активный)."""

    id: int
    started_at: datetime
    trigger_error_type: ErrorType | None

    model_config = ConfigDict(from_attributes=True)


class CheckResultBrief(BaseModel):
    """Краткая информация о результате проверки для графика/истории на дашборде."""

    id: int
    checked_at: datetime
    status: CheckStatus
    status_code: int | None
    latency_ms: int | None
    error_type: ErrorType | None

    model_config = ConfigDict(from_attributes=True)


class ServiceDashboardItem(BaseModel):
    """Элемент списка сервисов на дашборде: статус, latency, активный инцидент."""

    id: int
    name: str
    url: str
    current_status: CheckStatus
    last_check_at: datetime | None
    last_latency_ms: int | None
    is_active: bool
    active_incident: IncidentBrief | None

    model_config = ConfigDict(from_attributes=True)


class ServiceDashboardDetail(BaseModel):
    """Детали сервиса: последние чеки, история инцидентов, uptime за 24ч и 7д."""

    service: ServiceDashboardItem
    last_checks: list[CheckResultBrief]
    recent_incidents: list[IncidentRead]
    uptime_24h_percent: float | None
    uptime_7d_percent: float | None


class DashboardSummary(BaseModel):
    """Сводная статистика по сервисам пользователя: количество по статусам, инциденты, uptime."""

    total_services: int
    up_count: int
    down_count: int
    unknown_count: int
    active_incidents_count: int
    uptime_7d_percent: float | None
