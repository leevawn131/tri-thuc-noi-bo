from datetime import datetime, timedelta, timezone
from typing import Any

import bcrypt
import jwt

from app.core.config import get_settings


_DUMMY_PASSWORD_HASH = bcrypt.hashpw(b"knowdesk-dummy-timing-guard", bcrypt.gensalt(rounds=12)).decode("utf-8")


def hash_password(plain_password: str) -> str:
    salt = bcrypt.gensalt(rounds=12)
    return bcrypt.hashpw(plain_password.encode("utf-8"), salt).decode("utf-8")


def verify_password(plain_password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(plain_password.encode("utf-8"), password_hash.encode("utf-8"))
    except ValueError:
        return False


def dummy_verify_password(plain_password: str) -> None:
    """Spend comparable bcrypt time when an email does not exist to reduce timing enumeration."""
    verify_password(plain_password, _DUMMY_PASSWORD_HASH)


def create_access_token(payload: dict[str, Any], expires_minutes: int | None = None) -> str:
    settings = get_settings()
    ttl = expires_minutes or settings.jwt_access_token_expire_minutes
    now = datetime.now(timezone.utc)
    claims = {
        **payload,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=ttl)).timestamp()),
    }
    return jwt.encode(claims, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> dict[str, Any]:
    settings = get_settings()
    return jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])


def build_initials(full_name: str) -> str:
    parts = [part for part in (full_name or "").strip().split() if part]
    if not parts:
        return "ND"
    if len(parts) == 1:
        return parts[0][:2].upper()
    return f"{parts[0][0]}{parts[-1][0]}".upper()
