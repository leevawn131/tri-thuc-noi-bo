from functools import lru_cache
from typing import Callable
from fastapi import Depends, Header, HTTPException, status
import jwt

from app.core.config import get_settings
from app.core.rate_limit import LoginRateLimiter
from app.core.security import decode_access_token
from app.infrastructure.db import get_pool
from app.repositories.identity_repository import IdentityRepository
from app.schemas.identity import UserResponse
from app.services.identity_service import IdentityService


@lru_cache
def get_login_rate_limiter() -> LoginRateLimiter:
    settings = get_settings()
    return LoginRateLimiter(
        max_attempts_per_account=settings.login_max_attempts_per_account,
        max_attempts_per_ip=settings.login_max_attempts_per_ip,
        window_seconds=settings.login_window_seconds,
        lockout_seconds=settings.login_lockout_seconds,
    )


def get_identity_service() -> IdentityService:
    return IdentityService(IdentityRepository(get_pool()), login_limiter=get_login_rate_limiter())


def get_current_user(
    authorization: str | None = Header(default=None),
    service: IdentityService = Depends(get_identity_service),
) -> UserResponse:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Vui lòng đăng nhập để tiếp tục.",
        )
    token = authorization.split(" ", 1)[1].strip()
    try:
        claims = decode_access_token(token)
    except jwt.PyJWTError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Phiên đăng nhập đã hết hạn hoặc không hợp lệ.",
        )

    user_id = claims.get("sub")
    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token không hợp lệ.",
        )
    token_ver = claims.get("token_version")
    return service.get_current_user(
        str(user_id),
        expected_token_version=int(token_ver) if token_ver is not None else None,
    )


def require_roles(*allowed_roles: str) -> Callable[[UserResponse], UserResponse]:
    def dependency(current_user: UserResponse = Depends(get_current_user)) -> UserResponse:
        if current_user.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Bạn không có quyền thực hiện thao tác này.",
            )
        return current_user

    return dependency


def verify_internal_token(x_internal_token: str | None = Header(default=None)) -> None:
    settings = get_settings()
    if x_internal_token != settings.internal_service_token:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Internal service token is invalid.",
        )
