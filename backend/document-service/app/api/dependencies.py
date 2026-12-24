from fastapi import Depends, Header, HTTPException, status
import jwt

from app.clients.internal_clients import fetch_live_user
from app.core.config import get_settings
from app.infrastructure.db import get_pool
from app.repositories.document_repository import DocumentRepository
from app.services.document_service import AuthUser, DocumentService


def get_document_service() -> DocumentService:
    return DocumentService(DocumentRepository(get_pool()))


async def get_current_user(authorization: str | None = Header(default=None)) -> AuthUser:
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

    # Verify live status, role, department code, and token_version against identity-service
    try:
        live = await fetch_live_user(str(sub))
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Không thể xác minh quyền tài khoản hiện tại.",
        )
    if not live:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Tài khoản không tồn tại.")
    if live.get("status") != "ACTIVE":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Tài khoản đã bị tạm khóa.")
    claim_tv = claims.get("token_version")
    if claim_tv is not None and int(claim_tv) != int(live.get("tokenVersion") or 1):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Phiên đăng nhập đã hết hiệu lực do thay đổi quyền hoặc đơn vị. Vui lòng đăng nhập lại.",
        )

    return AuthUser(
        id=str(live["id"]),
        email=str(live.get("email", "")),
        full_name=str(live.get("fullName", "")),
        role=str(live.get("role", "EMPLOYEE")),
        department=str(live.get("department", "")),
        department_code=str(live.get("departmentCode", "")),
    )


def verify_internal_token(x_internal_token: str | None = Header(default=None)) -> None:
    if x_internal_token != get_settings().internal_service_token:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid internal token")
