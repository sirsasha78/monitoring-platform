from datetime import UTC, datetime, timedelta

from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_refresh_token
from app.modules.auth.repository import RefreshTokenRepository


async def test_refresh_success(client: AsyncClient, registered_user: dict[str, str]) -> None:
    """Успешная ротация refresh-токена выдаёт новую пару и отзывает старый."""

    response = await client.post(
        "/auth/login",
        data={"username": registered_user["email"], "password": registered_user["password"]},
    )
    assert response.status_code == 200
    refresh_token = response.json()["refresh_token"]

    response = await client.post("/auth/refresh", json={"refresh_token": refresh_token})
    assert response.status_code == 200
    new_access = response.json()["access_token"]
    new_refresh = response.json()["refresh_token"]

    assert new_refresh != refresh_token
    assert len(new_access) > 0

    response = await client.post("/auth/refresh", json={"refresh_token": new_refresh})
    assert response.status_code == 200

    response = await client.post("/auth/refresh", json={"refresh_token": refresh_token})
    assert response.status_code == 401


async def test_refresh_reuse_detection(
    client: AsyncClient, registered_user: dict[str, str]
) -> None:
    """Повторное использование старого refresh-токена отзывает все токены пользователя."""

    response = await client.post(
        "/auth/login",
        data={"username": registered_user["email"], "password": registered_user["password"]},
    )
    assert response.status_code == 200
    refresh_token = response.json()["refresh_token"]

    response = await client.post("/auth/refresh", json={"refresh_token": refresh_token})
    assert response.status_code == 200
    new_refresh = response.json()["refresh_token"]
    assert new_refresh != refresh_token

    response = await client.post("/auth/refresh", json={"refresh_token": refresh_token})
    assert response.status_code == 401

    response = await client.post("/auth/refresh", json={"refresh_token": new_refresh})
    assert response.status_code == 401

    response = await client.post(
        "/auth/login",
        data={"username": registered_user["email"], "password": registered_user["password"]},
    )
    assert response.status_code == 200


async def test_refresh_expired_token(
    client: AsyncClient, registered_user: dict[str, str], db_session: AsyncSession
) -> None:
    """Просроченный refresh-токен возвращает 401, даже если он не отозван."""

    response = await client.post(
        "/auth/login",
        data={"username": registered_user["email"], "password": registered_user["password"]},
    )
    assert response.status_code == 200
    refresh_token = response.json()["refresh_token"]

    repo = RefreshTokenRepository(db_session)

    token_obj = await repo.get_by_token_hash(hash_refresh_token(refresh_token))
    assert token_obj is not None
    token_obj.expires_at = datetime.now(UTC) - timedelta(days=1)
    await db_session.commit()

    response = await client.post("/auth/refresh", json={"refresh_token": refresh_token})
    assert response.status_code == 401
    assert token_obj.revoked_at is None


async def test_refresh_invalid_token(client: AsyncClient) -> None:
    """Невалидный refresh-токен возвращает 401."""

    response = await client.post("/auth/refresh", json={"refresh_token": "invalid-token"})
    assert response.status_code == 401
