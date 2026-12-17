from typing import Annotated

from fastapi import APIRouter, Depends, status
from fastapi.security import OAuth2PasswordRequestForm

from app.core.config import settings
from app.core.rate_limit import rate_limiter_factory
from app.modules.auth.dependencies import AuthServiceDep, CurrentUserDep
from app.modules.auth.models import User
from app.modules.auth.schemas import RefreshTokenRequest, Token, UserRead, UserRegister

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post(
    "/register",
    response_model=UserRead,
    status_code=status.HTTP_201_CREATED,
    dependencies=[
        Depends(rate_limiter_factory("register", settings.rate_limit_register_per_minute, 60))
    ],
)
async def register(data: UserRegister, service: AuthServiceDep) -> UserRead:
    """Регистрирует нового пользователя."""

    user = await service.register(data)
    return UserRead.model_validate(user)


@router.post(
    "/login",
    response_model=Token,
    dependencies=[
        Depends(rate_limiter_factory("login", settings.rate_limit_login_per_minute, 60))
    ],
)
async def login(
    form: Annotated[OAuth2PasswordRequestForm, Depends()], service: AuthServiceDep
) -> Token:
    """Аутентифицирует пользователя и выдаёт пару токенов (access + refresh).
    По стандарту OAuth2: передайте `username` (ваш email) и `password`
    в формате `application/x-www-form-urlencoded`."""

    access, refresh = await service.login(form.username, form.password)

    return Token(access_token=access, refresh_token=refresh)


@router.post(
    "/refresh",
    response_model=Token,
    dependencies=[
        Depends(rate_limiter_factory("refresh", settings.rate_limit_login_per_minute, 60))
    ],
)
async def refresh(data: RefreshTokenRequest, service: AuthServiceDep) -> Token:
    """Обновляет пару токенов по refresh-токену."""

    access, new_refresh = await service.rotate_refresh_token(data.refresh_token)

    return Token(access_token=access, refresh_token=new_refresh)


@router.get("/me", response_model=UserRead)
async def me(current_user: CurrentUserDep) -> User:
    """Возвращает текущего пользователя"""

    return current_user
