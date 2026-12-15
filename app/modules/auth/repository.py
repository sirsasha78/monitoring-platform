from datetime import UTC, datetime

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.auth.models import RefreshToken, User


class UserRepository:
    """Класс репозитория для пользователей."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_by_id(self, user_id: int) -> User | None:
        """Метод для получения пользователя по ID."""

        user = await self._session.get(User, user_id)

        return user

    async def get_by_email(self, email: str) -> User | None:
        """Метод для получения пользователя по email."""

        stmt = select(User).where(User.email == email)
        result = await self._session.execute(stmt)

        return result.scalar_one_or_none()

    async def get_by_username(self, username: str) -> User | None:
        """Метод для получения пользователя по username."""

        stmt = select(User).where(User.username == username)
        result = await self._session.execute(stmt)

        return result.scalar_one_or_none()

    async def exists_by_email(self, email: str) -> bool:
        """Метод для проверки существования пользователя по email."""

        stmt = select(User.id).where(User.email == email).limit(1)
        result = await self._session.execute(stmt)

        return result.scalar_one_or_none() is not None

    async def exists_by_username(self, username: str) -> bool:
        """Метод для проверки существования пользователя по username."""

        stmt = select(User.id).where(User.username == username).limit(1)
        result = await self._session.execute(stmt)

        return result.scalar_one_or_none() is not None

    async def add(self, user: User) -> User:
        """Метод для добавления пользователя."""

        self._session.add(user)
        await self._session.flush()

        return user


class RefreshTokenRepository:
    """Класс репозитория для refresh-токенов."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create(self, token: RefreshToken) -> RefreshToken:
        """Добавляет refresh-токен в БД."""

        self._session.add(token)
        await self._session.flush()

        return token

    async def get_by_token_hash(self, token_hash: str) -> RefreshToken | None:
        """Находит refresh-токен по хешу."""

        stmt = select(RefreshToken).where(RefreshToken.token_hash == token_hash)
        result = await self._session.execute(stmt)

        return result.scalar_one_or_none()

    async def revoke_all_for_user(self, user_id: int) -> None:
        """Отзывает все активные refresh-токены пользователя."""

        stmt = (
            update(RefreshToken)
            .where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
            .values(revoked_at=datetime.now(UTC))
        )
        await self._session.execute(stmt)

    async def mark_revoked(self, token: RefreshToken, replaced_by_id: int | None = None) -> None:
        """Помечает токен как отозванный (использованный)."""

        token.revoked_at = datetime.now(UTC)
        token.replaced_by_id = replaced_by_id
        await self._session.flush()
