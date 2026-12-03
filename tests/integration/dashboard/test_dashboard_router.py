from datetime import UTC, datetime, timedelta

from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.incidents.enums import IncidentStatus
from app.modules.incidents.models import Incident
from app.modules.monitoring.enums import CheckStatus, ErrorType
from app.modules.monitoring.models import CheckResult, Service


async def _create_service(
    db_session: AsyncSession,
    user_id: int,
    name: str = "test",
) -> Service:
    """Создаёт Service напрямую (для тестов с конкретным current_status)."""
    service = Service(
        user_id=user_id,
        name=name,
        url="https://example.com",
        interval_seconds=60,
        is_active=True,
    )
    db_session.add(service)
    await db_session.commit()
    await db_session.refresh(service)

    return service


async def _create_check(
    db_session: AsyncSession,
    checked_at: datetime,
    service_id: int,
    status: CheckStatus = CheckStatus.UP,
    latency_ms=None,
) -> CheckResult:
    """Создаёт CheckResult напрямую."""

    check_result = CheckResult(
        service_id=service_id,
        checked_at=checked_at,
        status=status,
        status_code=None,
        latency_ms=latency_ms,
        error_type=None,
        error_message=None,
    )
    db_session.add(check_result)
    await db_session.commit()
    await db_session.refresh(check_result)

    return check_result


async def _create_incident(
    db_session: AsyncSession,
    service_id: int,
    status: IncidentStatus = IncidentStatus.OPEN,
    started_at: datetime | None = None,
) -> Incident:
    """Хелпер для создания инцидента."""

    incident = Incident(
        service_id=service_id,
        started_at=started_at or datetime.now(UTC),
        status=status,
        trigger_error_type=ErrorType.TIMEOUT,
    )
    db_session.add(incident)
    await db_session.commit()
    await db_session.refresh(incident)

    return incident


async def test_dashboard_services_empty(
    client: AsyncClient, auth_headers: dict[str, str]
) -> None:
    """Нет сервисов → GET /dashboard/services → 200, []."""

    response = await client.get("/dashboard/services", headers=auth_headers)
    assert response.status_code == 200
    assert response.json() == []


async def test_dashboard_services_with_status(
    client: AsyncClient,
    auth_headers: dict[str, str],
    registered_user: dict[str, str],
    db_session: AsyncSession,
) -> None:
    """2 сервиса: up с latency, down без latency → поля в списке корректны."""

    user_id = int(registered_user["id"])

    service_up = await _create_service(db_session, user_id)
    service_up.current_status = CheckStatus.UP
    service_up.last_check_at = datetime.now(UTC) - timedelta(seconds=30)
    await db_session.commit()

    service_down = await _create_service(db_session, user_id)
    service_down.current_status = CheckStatus.DOWN
    service_down.last_check_at = datetime.now(UTC) - timedelta(seconds=10)
    await db_session.commit()

    await _create_check(
        db_session,
        checked_at=datetime.now(UTC) - timedelta(minutes=5),
        service_id=service_up.id,
        status=CheckStatus.UP,
        latency_ms=100,
    )
    await _create_check(
        db_session,
        checked_at=datetime.now(UTC) - timedelta(seconds=30),
        service_id=service_up.id,
        status=CheckStatus.UP,
        latency_ms=232,
    )
    await _create_check(
        db_session,
        checked_at=datetime.now(UTC) - timedelta(seconds=30),
        service_id=service_down.id,
        status=CheckStatus.DOWN,
        latency_ms=None,
    )

    response = await client.get("/dashboard/services", headers=auth_headers)
    assert response.status_code == 200
    data = response.json()
    assert len(data) == 2

    by_id = {item["id"]: item for item in data}
    assert by_id[service_up.id]["name"] == "test"
    assert by_id[service_up.id]["url"] == "https://example.com"
    assert by_id[service_up.id]["current_status"] == CheckStatus.UP
    assert by_id[service_up.id]["last_latency_ms"] == 232
    assert by_id[service_up.id]["active_incident"] is None

    assert by_id[service_down.id]["current_status"] == CheckStatus.DOWN
    assert by_id[service_down.id]["last_latency_ms"] is None
    assert by_id[service_up.id]["last_check_at"] is not None
    assert by_id[service_down.id]["last_check_at"] is not None


async def test_dashboard_services_with_incident(
    client: AsyncClient,
    auth_headers: dict[str, str],
    registered_user: dict[str, str],
    db_session: AsyncSession,
) -> None:
    """Сервис с открытым инцидентом → active_incident заполнен."""

    user_id = int(registered_user["id"])

    service = await _create_service(db_session, user_id)
    service.current_status = CheckStatus.DOWN
    await db_session.commit()

    incident = await _create_incident(
        db_session,
        service_id=service.id,
        status=IncidentStatus.OPEN,
        started_at=datetime.now(UTC) - timedelta(hours=1),
    )

    response = await client.get("/dashboard/services", headers=auth_headers)
    assert response.status_code == 200
    data = response.json()
    assert len(data) == 1

    assert data[0]["active_incident"] is not None
    assert data[0]["active_incident"]["id"] == incident.id
    assert data[0]["active_incident"]["trigger_error_type"] == "timeout"


async def test_dashboard_services_isolation(
    client: AsyncClient,
    db_session: AsyncSession,
    registered_user: dict[str, str],
    second_user: dict[str, str],
    auth_headers: dict[str, str],
    second_user_headers: dict[str, str],
) -> None:
    """User A видит только свои, User B — только свои."""

    user1_id = int(registered_user["id"])
    user2_id = int(second_user["id"])

    await _create_service(db_session, user1_id)
    await _create_service(db_session, user1_id)
    await _create_service(db_session, user2_id)

    response = await client.get("/dashboard/services", headers=auth_headers)
    assert response.status_code == 200
    assert len(response.json()) == 2

    response = await client.get("/dashboard/services", headers=second_user_headers)
    assert response.status_code == 200
    assert len(response.json()) == 1


async def test_dashboard_service_detail(
    client: AsyncClient,
    db_session: AsyncSession,
    registered_user: dict[str, str],
    auth_headers: dict[str, str],
) -> None:
    """Детали сервиса: last_checks, recent_incidents, uptime_24h/7d."""

    user_id = int(registered_user["id"])
    now = datetime.now(UTC)

    service = await _create_service(db_session, user_id)
    await _create_check(
        db_session,
        service_id=service.id,
        checked_at=now - timedelta(hours=4),
        status=CheckStatus.UP,
        latency_ms=150,
    )
    await _create_check(
        db_session,
        service_id=service.id,
        checked_at=now - timedelta(hours=2),
        status=CheckStatus.DOWN,
        latency_ms=180,
    )
    await _create_check(
        db_session,
        service_id=service.id,
        checked_at=now - timedelta(minutes=10),
        status=CheckStatus.UP,
    )
    await _create_check(
        db_session,
        service_id=service.id,
        checked_at=now - timedelta(seconds=30),
        status=CheckStatus.DOWN,
        latency_ms=232,
    )
    await _create_incident(db_session, service_id=service.id, status=IncidentStatus.RESOLVED)

    response = await client.get(f"/dashboard/services/{service.id}", headers=auth_headers)
    assert response.status_code == 200
    data = response.json()

    assert data["service"]["id"] == service.id
    assert data["service"]["current_status"] == "unknown"
    assert data["service"]["last_latency_ms"] == 232
    assert len(data["last_checks"]) == 4
    assert len(data["recent_incidents"]) == 1
    assert data["uptime_24h_percent"] == 50.0
    assert data["uptime_7d_percent"] == 50.0


async def test_dashboard_service_detail_foreign_returns_404(
    client: AsyncClient,
    db_session: AsyncSession,
    registered_user: dict[str, str],
    second_user_headers: dict[str, str],
) -> None:
    """GET /dashboard/services/{id} чужого сервиса → 404."""

    user_id = int(registered_user["id"])

    service = await _create_service(db_session, user_id)

    response = await client.get(f"/dashboard/services/{service.id}", headers=second_user_headers)
    assert response.status_code == 404
    assert response.json()["detail"] == "Сервис не найден."
