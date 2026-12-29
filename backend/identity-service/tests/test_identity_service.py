from fastapi import HTTPException
from pydantic import ValidationError
import pytest

from app.core.rate_limit import LoginRateLimiter
from app.core.security import build_initials, create_access_token, decode_access_token, hash_password, verify_password
from app.repositories.identity_repository import IdentityRepository
from app.schemas.identity import (
    AIBehaviorSettings,
    BrandingSettings,
    CreateUserRequest,
    GovernanceSettings,
    RagConfigSettings,
    UpdateSettingsRequest,
    UpdateUserRequest,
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
                "department_code": "BAN_GIAM_HIEU",
                "default_scope_code": "ADMIN_ONLY",
                "token_version": 1,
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
                "department_code": "PHONG_KH_TC",
                "default_scope_code": "PHONG_KH_TC",
                "token_version": 1,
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
            "org_profile": "vinhuni",
            "org_name": "Trường Đại học Vinh",
            "org_short_name": "ĐH Vinh",
            "assistant_display_name": "KnowDesk AI",
            "org_domain_config": {},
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
            "department_code": "PHONG_DAO_TAO",
            "default_scope_code": "PHONG_DAO_TAO",
            "token_version": 1,
            "status": "ACTIVE",
            "last_active_at": None,
            "permissions": ["chat:ask"],
        }
        self.users[uid] = user
        return user

    def update_user(self, user_id, **kwargs):
        u = self.users.get(user_id)
        if not u:
            return None
        if kwargs.get("role_code"):
            u["role_code"] = kwargs["role_code"]
        if kwargs.get("department_name"):
            u["department"] = kwargs["department_name"]
        if kwargs.get("status"):
            u["status"] = kwargs["status"]
        if kwargs.get("bump_token_version"):
            u["token_version"] = int(u.get("token_version", 1)) + 1
        return u

    def get_settings(self):
        return dict(self.settings)

    def update_settings(self, **kwargs):
        self.settings.update(kwargs)
        return dict(self.settings)


def test_password_hash_and_jwt_roundtrip():
    hashed = hash_password("Secret@2026")
    assert verify_password("Secret@2026", hashed)
    assert not verify_password("wrong", hashed)

    token = create_access_token({"sub": "u1", "role": "ADMIN", "token_version": 1})
    claims = decode_access_token(token)
    assert claims["sub"] == "u1"
    assert claims["role"] == "ADMIN"
    assert claims["token_version"] == 1


def test_authenticate_and_token_version_invalidation():
    svc = IdentityService(FakeIdentityRepo())
    res = svc.authenticate("minh.anh@knowdesk.vn", "Admin@123")
    assert res.user.email == "minh.anh@knowdesk.vn"
    assert res.user.tokenVersion == 1
    assert res.accessToken

    # Role change bumps token_version -> old token immediately rejected!
    updated = svc.update_user("u1", UpdateUserRequest(department="Phòng Đào tạo"))
    assert updated.tokenVersion == 2
    with pytest.raises(HTTPException) as stale_exc:
        svc.get_current_user("u1", expected_token_version=1)
    assert stale_exc.value.status_code == 401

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


def test_rag_config_preserves_zero_values_and_branding_profile():
    svc = IdentityService(FakeIdentityRepo())
    updated = svc.update_settings(
        UpdateSettingsRequest(
            aiBehavior=AIBehaviorSettings(strictness="flexible", tone="concise", alwaysShowCitations=False),
            governance=GovernanceSettings(uploadPermission="all", remindStaleDocuments=False),
            ragConfig=RagConfigSettings(
                topK=8,
                scoreThreshold=0.0,
                relativeScoreRatio=0.0,
                maxContextChunks=4,
                maxCitations=4,
                temperature=0.0,
                topP=0.85,
                numCtx=8192,
                maxBullets=8,
                chunkMaxChars=900,
                chunkOverlapChars=0,
                ocrPdfDpi=250,
            ),
            branding=BrandingSettings(
                orgProfile="enterprise",
                orgName="Công ty Cổ phần ABC",
                orgShortName="ABC",
                assistantDisplayName="Trợ lý ABC",
            ),
        )
    )
    assert updated.ragConfig.scoreThreshold == 0.0
    assert updated.ragConfig.relativeScoreRatio == 0.0
    assert updated.ragConfig.temperature == 0.0
    assert updated.ragConfig.chunkOverlapChars == 0
    assert updated.branding.orgName == "Công ty Cổ phần ABC"
    # Connectors must honestly report unavailable!
    assert all(not ds.available for ds in updated.dataSources)

    pub = svc.get_public_profile()
    assert pub.orgProfile == "enterprise"
    assert pub.assistantDisplayName == "Trợ lý ABC"

    with pytest.raises(ValidationError):
        RagConfigSettings(chunkMaxChars=500, chunkOverlapChars=500)


def test_login_brute_force_lockout_and_reset_on_success():
    now = [1000.0]
    limiter = LoginRateLimiter(
        max_attempts_per_account=3,
        max_attempts_per_ip=10,
        window_seconds=300,
        lockout_seconds=600,
        clock=lambda: now[0],
    )
    svc = IdentityService(FakeIdentityRepo(), login_limiter=limiter)

    # 2 failed attempts -> 401
    for _ in range(2):
        with pytest.raises(HTTPException) as exc:
            svc.authenticate("minh.anh@knowdesk.vn", "wrong", client_ip="203.0.113.10")
        assert exc.value.status_code == 401

    # 3rd failed attempt triggers lockout -> 429 with Retry-After
    with pytest.raises(HTTPException) as locked:
        svc.authenticate("minh.anh@knowdesk.vn", "wrong", client_ip="203.0.113.10")
    assert locked.value.status_code == 429
    assert int(locked.value.headers["Retry-After"]) >= 599

    # Even right password is blocked during lockout
    with pytest.raises(HTTPException) as still_locked:
        svc.authenticate("minh.anh@knowdesk.vn", "Admin@123", client_ip="203.0.113.10")
    assert still_locked.value.status_code == 429

    # After lockout expires, valid login succeeds and resets counter
    now[0] += 601.0
    res = svc.authenticate("minh.anh@knowdesk.vn", "Admin@123", client_ip="203.0.113.10")
    assert res.user.email == "minh.anh@knowdesk.vn"


def test_identity_repository_uses_parameterized_queries_against_sqli():
    executed = []

    class FakeCursor:
        def fetchone(self):
            return None

    class FakeConn:
        def __enter__(self):
            return self

        def __exit__(self, *_a):
            return False

        def execute(self, sql, params=None):
            executed.append((sql, params))
            return FakeCursor()

    class FakePool:
        def connection(self):
            return FakeConn()

    repo = IdentityRepository(FakePool())
    payload = "admin' OR '1'='1; --"
    repo.get_user_by_email(payload)
    assert len(executed) == 1
    sql, params = executed[0]
    assert payload not in sql
    assert "%s" in sql
    assert params == (payload,)
