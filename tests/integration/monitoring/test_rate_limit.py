from httpx import AsyncClient

from app.core.config import settings


async def test_create_service_rate_limit(
    client: AsyncClient, auth_headers: dict[str, str]
) -> None:
    """После превышения лимита создание сервиса возвращает 429."""

    limit = settings.rate_limit_services_per_minute

    for i in range(limit):
        response = await client.post(
            "/services",
            json={
                "name": f"Service {i}",
                "url": f"https://example.com/{i}",
                "interval_seconds": 30,
            },
            headers=auth_headers,
        )
        assert response.status_code == 201

    response = await client.post(
        "/services",
        json={
            "name": "Over limit",
            "url": "https://example.com/over",
            "interval_seconds": 30,
        },
        headers=auth_headers,
    )
    assert response.status_code == 429
