from fastapi import HTTPException
import pytest

from app.core.security import build_initials, create_access_token, decode_access_token, hash_password, verify_password
from app.schemas.identity import CreateUserRequest
from app.services.identity_service import IdentityService


class FakeIdentityRepo:
    def __init__(self):
        pw = hash_password("Admin@123")
        self.users = {
            "u1": {
                "id": "u1",
                "email": "minh.anh@knowdesk.vn",
                "password_hash": pw,
                "full_name": "Minh Anh",
                "initials": "MA",
                "title": "Trưởng nhóm CSKH",
                "role_code": "ADMIN",
                "role_label": "Quản trị viên",
                "department": "CSKH",
                "status": "ACTIVE",
                "last_active_at": None,
                "permissions": ["chat:ask", "users:manage"],
            },
            "u2": {
                "id": "u2",
                "email": "quoc.bao@knowdesk.vn",
                "password_hash": hash_password("Employee@123"),
                "full_name": "Quốc Bảo",
                "initials": "QB",
                "title": "Nhân viên kho vận",
                "role_code": "EMPLOYEE",
                "role_label": "Nhân viên",
                "department": "Vận hành",
                "status": "INACTIVE",
                "last_active_at": None,
                "permissions": ["chat:ask"],
            },
        }
        self.settings = {
            "strictness": "strict",
            "tone": "friendly",
            "always_show_citations": True,
            "upload_permission": "leaders",
            "remind_stale_documents": True,
        }

    def get_user_by_email(self, email):
        return next((u for u in self.users.values() if u["email"].lower() == email.lower()), None)

    def get_user_by_id(self, user_id):
        return self.users.get(user_id)

    def touch_last_active(self, user_id):
        pass

    def list_users(self):
        return list(self.users.values())

    def create_user(self, *, email, password_hash, full_name, title, role_code, department_name):
        uid = f"u{len(self.users) + 1}"
        user = {
            "id": uid,
            "email": email.lower(),
            "password_hash": password_hash,
            "full_name": full_name,
            "initials": build_initials(full_name),
            "title": title,
            "role_code": role_code,
            "role_label": "Nhân viên",
            "department": department_name,
            "status": "ACTIVE",
            "last_active_at": None,
            "permissions": ["chat:ask"],
        }
        self.users[uid] = user
        return user


def test_password_hash_and_jwt_roundtrip():
    hashed = hash_password("Secret@2026")
    assert verify_password("Secret@2026", hashed)
    assert not verify_password("wrong", hashed)

    token = create_access_token({"sub": "u1", "role": "ADMIN"})
    claims = decode_access_token(token)
    assert claims["sub"] == "u1"
    assert claims["role"] == "ADMIN"


def test_authenticate_active_and_inactive_users():
    svc = IdentityService(FakeIdentityRepo())
    res = svc.authenticate("minh.anh@knowdesk.vn", "Admin@123")
    assert res.user.email == "minh.anh@knowdesk.vn"
    assert res.accessToken

    with pytest.raises(HTTPException) as exc:
        svc.authenticate("minh.anh@knowdesk.vn", "wrong-pw")
    assert exc.value.status_code == 401

    with pytest.raises(HTTPException) as exc_inactive:
        svc.authenticate("quoc.bao@knowdesk.vn", "Employee@123")
    assert exc_inactive.value.status_code == 403


def test_create_user_duplicate_email_fails():
    svc = IdentityService(FakeIdentityRepo())
    created = svc.create_user(
        CreateUserRequest(
            fullName="Nguyễn Văn An",
            email="an.nguyen@knowdesk.vn",
            role="EMPLOYEE",
            department="CSKH",
        )
    )
    assert created.initials == "NA"

    with pytest.raises(HTTPException) as dup:
        svc.create_user(
            CreateUserRequest(
                fullName="Duplicate",
                email="an.nguyen@knowdesk.vn",
                role="EMPLOYEE",
                department="CSKH",
            )
        )
    assert dup.value.status_code == 409
