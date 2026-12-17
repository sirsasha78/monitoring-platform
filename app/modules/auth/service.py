from datetime import UTC, datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.security import (
    create_access_token,
    generate_refresh_token,
    hash_password,
    hash_refresh_token,
    verify_password,
)
from app.modules.auth.exceptions import (
    EmailAlreadyExistsError,
    InactiveUserError,
    InvalidCredentialsError,
    InvalidRefreshTokenError,
    UsernameAlreadyExistsError,
)
from app.modules.auth.models import RefreshToken, User
from app.modules.auth.repository import RefreshTokenRepository, UserRepository
from app.modules.auth.schemas import UserRegister

_DUMMY_PASSWORD_HASH = hash_password("dummy-password-for-timing-protection")


class AuthService:
    """Сервис аутентификации: регистрация и логин."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self._repo = UserRepository(session)
        self._refresh_repo = RefreshTokenRepository(session)

    async def create_refresh_token(self, user_id: int) -> tuple[str, RefreshToken]:
        """Создаёт новый refresh-токен для пользователя."""

        token = generate_refresh_token()
        token_hash = hash_refresh_token(token)

        refresh_token = RefreshToken(
            user_id=user_id,
            token_hash=token_hash,
            expires_at=datetime.now(UTC) + timedelta(days=settings.jwt_refresh_token_expire_days),
        )
        await self._refresh_repo.create(refresh_token)

        return token, refresh_token

    async def rotate_refresh_token(self, old_token: str) -> tuple[str, str]:
        """Ротирует refresh-токен и возвращает новую пару токенов."""

        token_hash = hash_refresh_token(old_token)
        token = await self._refresh_repo.get_by_token_hash(token_hash)
        if token is None:
            raise InvalidRefreshTokenError("Невалидный токен.")

        if token.revoked_at is not None:
            await self._refresh_repo.revoke_all_for_user(token.user_id)
            await self._session.commit()
            raise InvalidRefreshTokenError("Токен отозван.")

        if token.expires_at < datetime.now(UTC):
            raise InvalidRefreshTokenError("Просроченный токен.")

        new_token, new_token_obj = await self.create_refresh_token(token.user_id)
        await self._refresh_repo.mark_revoked(token, new_token_obj.id)

        new_access = create_access_token(token.user_id)
        await self._session.commit()

        return new_access, new_token

    async def register(self, data: UserRegister) -> User:
        """Регистрирует нового пользователя."""

        if await self._repo.exists_by_email(data.email):
            raise EmailAlreadyExistsError("Пользователь с таким email уже существует.")
        if await self._repo.exists_by_username(data.username):
            raise UsernameAlreadyExistsError("Пользователь с таким именем уже существует.")

        password_hash = hash_password(data.password)
        user = User(username=data.username, email=data.email, password_hash=password_hash)

        await self._repo.add(user)
        await self._session.commit()
        await self._session.refresh(user)

        return user

    async def login(self, email: str, password: str) -> tuple[str, str]:
        """Аутентифицирует пользователя и возвращает пару (access, refresh)."""

        user = await self._repo.get_by_email(email)

        if user is None:
            verify_password(password, _DUMMY_PASSWORD_HASH)
            raise InvalidCredentialsError("Неверный email или пароль.")

        if not verify_password(password, user.password_hash):
            raise InvalidCredentialsError("Неверный email или пароль.")

        if not user.is_active:
            raise InactiveUserError("Пользователь не активен.")

        refresh_token, _ = await self.create_refresh_token(user.id)
        access_token = create_access_token(user.id)
        await self._session.commit()

        return access_token, refresh_token
