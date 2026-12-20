from fastapi import HTTPException
from pydantic import ValidationError
import pytest

from app.core.security import build_initials, create_access_token, decode_access_token, hash_password, verify_password
from app.schemas.identity import (
    AIBehaviorSettings,
    CreateUserRequest,
    GovernanceSettings,
    RagConfigSettings,
    UpdateSettingsRequest,
)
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
                "title": "Quản trị hệ thống ĐH Vinh",
                "role_code": "ADMIN",
                "role_label": "Quản trị viên",
                "department": "Ban Giám hiệu",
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
                "title": "Chuyên viên tài chính",
                "role_code": "EMPLOYEE",
                "role_label": "Cán bộ / Giảng viên",
                "department": "Phòng KH-TC",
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
            "retrieval_top_k": 5,
            "retrieval_score_threshold": 0.30,
            "relative_score_ratio": 0.72,
            "max_context_chunks": 3,
            "max_citations": 3,
            "llm_temperature": 0.10,
            "llm_top_p": 0.90,
            "llm_num_ctx": 4096,
            "max_bullets": 6,
            "chunk_max_chars": 700,
            "chunk_overlap_chars": 120,
            "ocr_pdf_dpi": 200,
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
            "role_label": "Cán bộ / Giảng viên",
            "department": department_name,
            "status": "ACTIVE",
            "last_active_at": None,
            "permissions": ["chat:ask"],
        }
        self.users[uid] = user
        return user

    def get_settings(self):
        return dict(self.settings)

    def update_settings(self, **kwargs):
        self.settings.update(kwargs)
        return dict(self.settings)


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
            department="Phòng Đào tạo",
        )
    )
    assert created.initials == "NA"

    with pytest.raises(HTTPException) as dup:
        svc.create_user(
            CreateUserRequest(
                fullName="Duplicate",
                email="an.nguyen@knowdesk.vn",
                role="EMPLOYEE",
                department="Phòng Đào tạo",
            )
        )
    assert dup.value.status_code == 409


def test_rag_config_settings_roundtrip_and_validation():
    svc = IdentityService(FakeIdentityRepo())

    initial = svc.get_settings()
    assert initial.ragConfig.topK == 5
    assert initial.ragConfig.chunkMaxChars == 700
    assert initial.ragConfig.ocrPdfDpi == 200

    updated = svc.update_settings(
        UpdateSettingsRequest(
            aiBehavior=AIBehaviorSettings(strictness="flexible", tone="concise", alwaysShowCitations=False),
            governance=GovernanceSettings(uploadPermission="all", remindStaleDocuments=False),
            ragConfig=RagConfigSettings(
                topK=8,
                scoreThreshold=0.25,
                relativeScoreRatio=0.65,
                maxContextChunks=4,
                maxCitations=4,
                temperature=0.25,
                topP=0.85,
                numCtx=8192,
                maxBullets=8,
                chunkMaxChars=900,
                chunkOverlapChars=150,
                ocrPdfDpi=250,
            ),
        )
    )
    assert updated.ragConfig.topK == 8
    assert updated.ragConfig.numCtx == 8192
    assert updated.ragConfig.ocrPdfDpi == 250

    internal = svc.get_internal_settings()
    assert internal.ragConfig.topK == 8
    assert internal.ragConfig.temperature == 0.25
    assert internal.ragConfig.chunkMaxChars == 900

    # Preserves existing ragConfig when omitted by older clients
    preserved = svc.update_settings(
        UpdateSettingsRequest(
            aiBehavior=AIBehaviorSettings(strictness="strict", tone="friendly", alwaysShowCitations=True),
            governance=GovernanceSettings(uploadPermission="leaders", remindStaleDocuments=True),
        )
    )
    assert preserved.ragConfig.topK == 8

    with pytest.raises(ValidationError):
        RagConfigSettings(chunkMaxChars=500, chunkOverlapChars=500)
