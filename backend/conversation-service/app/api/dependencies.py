from dataclasses import dataclass
from fastapi import Depends, Header, HTTPException, status
import httpx
import jwt

from app.core.config import get_settings
from app.infrastructure.db import get_pool
from app.repositories.conversation_repository import ConversationRepository
from app.services.conversation_service import ConversationService


@dataclass
class LiveUser:
    id: str
    role: str
    department: str
    department_code: str = ""


def get_conversation_service() -> ConversationService:
    return ConversationService(ConversationRepository(get_pool()))


async def get_current_user(authorization: str | None = Header(default=None)) -> LiveUser:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Vui lòng đăng nhập để tiếp tục.",
        )
    token = authorization.split(" ", 1)[1].strip()
    settings = get_settings()
    try:
        claims = jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
    except jwt.PyJWTError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Phiên đăng nhập không hợp lệ hoặc đã hết hạn.",
        )
    sub = claims.get("sub")
    if not sub:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token không hợp lệ.")

    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            r = await client.get(
                f"{settings.identity_service_url.rstrip('/')}/internal/users/{sub}",
                headers={"X-Internal-Token": settings.internal_service_token},
            )
        if r.status_code == 404:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Tài khoản không tồn tại.")
        r.raise_for_status()
        live = r.json()
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Không thể xác minh quyền tài khoản hiện tại.",
        )

    if live.get("status") != "ACTIVE":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Tài khoản đã bị tạm khóa.")
    claim_tv = claims.get("token_version")
    if claim_tv is not None and int(claim_tv) != int(live.get("tokenVersion") or 1):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Phiên đăng nhập đã hết hiệu lực do thay đổi quyền hoặc đơn vị. Vui lòng đăng nhập lại.",
        )

    return LiveUser(
        id=str(live["id"]),
        role=str(live.get("role", "EMPLOYEE")),
        department=str(live.get("department", "")),
        department_code=str(live.get("departmentCode", "")),
    )


def get_current_user_id(user: LiveUser = Depends(get_current_user)) -> str:
    return user.id


def verify_internal_token(x_internal_token: str | None = Header(default=None)) -> None:
    if x_internal_token != get_settings().internal_service_token:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid internal token")
