from fastapi import Depends, Header, HTTPException, status
import jwt

from app.core.config import get_settings
from app.infrastructure.db import get_pool
from app.repositories.document_repository import DocumentRepository
from app.services.document_service import AuthUser, DocumentService


def get_document_service() -> DocumentService:
    return DocumentService(DocumentRepository(get_pool()))


def get_current_user(authorization: str | None = Header(default=None)) -> AuthUser:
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
    return AuthUser(
        id=str(sub),
        email=str(claims.get("email", "")),
        full_name=str(claims.get("full_name", "")),
        role=str(claims.get("role", "EMPLOYEE")),
        department=str(claims.get("department", "")),
    )


def verify_internal_token(x_internal_token: str | None = Header(default=None)) -> None:
    if x_internal_token != get_settings().internal_service_token:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid internal token")
