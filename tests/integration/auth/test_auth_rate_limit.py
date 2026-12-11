from httpx import AsyncClient


async def test_login_rate_limit(client: AsyncClient, user_data: dict[str, str]) -> None:
    """После превышения лимита логин возвращает 429."""

    await client.post("/auth/register", json=user_data)

    for _ in range(5):
        response = await client.post(
            "/auth/login",
            data={"username": user_data["email"], "password": user_data["password"]},
        )
        assert response.status_code == 200

    response = await client.post(
        "/auth/login", data={"username": user_data["email"], "password": user_data["password"]}
    )
    assert response.status_code == 429
