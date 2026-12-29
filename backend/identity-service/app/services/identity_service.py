from typing import Any
from fastapi import HTTPException, status

from app.core.rate_limit import LoginRateLimiter
from app.core.security import create_access_token, dummy_verify_password, hash_password, verify_password
from app.repositories.identity_repository import IdentityRepository
from app.schemas.identity import (
    AIBehaviorSettings,
    BrandingSettings,
    CreateUserRequest,
    DataSourceItem,
    GovernanceSettings,
    InternalSettingsResponse,
    InternalUserInfo,
    LoginResponse,
    RagConfigSettings,
    SystemSettingsResponse,
    UpdateSettingsRequest,
    UpdateUserRequest,
    UserResponse,
    UserStatsResponse,
    format_last_active,
)

ROLE_LABELS = {
    "ADMIN": "Quản trị viên",
    "KNOWLEDGE_MANAGER": "Quản lý tri thức",
    "EMPLOYEE": "Cán bộ / Giảng viên",
}


def _build_connectors_status(org_short_name: str) -> list[DataSourceItem]:
    return [
        DataSourceItem(
            id="src-gdrive",
            name=f"Google Drive {org_short_name}",
            icon="cloud_done",
            available=False,
            connected=False,
            autoSync=False,
            statusLabel="Chưa khả dụng",
            description="Tích hợp đồng bộ tự động Google Drive chưa khả dụng trong phiên bản hiện tại. Vui lòng tải file trực tiếp tại mục Quản lý tài liệu.",
        ),
        DataSourceItem(
            id="src-notion",
            name=f"Cổng thông tin / Trang nội bộ {org_short_name}",
            icon="article",
            available=False,
            connected=False,
            autoSync=False,
            statusLabel="Chưa khả dụng",
            description="Tích hợp đồng bộ tự động cổng thông tin nội bộ chưa khả dụng trong phiên bản hiện tại.",
        ),
        DataSourceItem(
            id="src-web",
            name="Website công khai / nhập từ manifest",
            icon="language",
            available=False,
            connected=False,
            autoSync=False,
            statusLabel="Chưa khả dụng",
            description="Đồng bộ web tự động chưa bật. Bạn có thể chuẩn bị gói tài liệu ngoại tuyến qua scripts/crawl_vinhuni_docs.py --import-manifest.",
        ),
    ]


def _build_rag_config(row: dict[str, Any]) -> RagConfigSettings:
    """Map database settings row to RagConfigSettings preserving valid 0 values."""
    def _val(key: str, default: Any) -> Any:
        v = row.get(key)
        return default if v is None else v

    return RagConfigSettings(
        topK=int(_val("retrieval_top_k", 5)),
        scoreThreshold=float(_val("retrieval_score_threshold", 0.30)),
        relativeScoreRatio=float(_val("relative_score_ratio", 0.72)),
        maxContextChunks=int(_val("max_context_chunks", 3)),
        maxCitations=int(_val("max_citations", 3)),
        temperature=float(_val("llm_temperature", 0.10)),
        topP=float(_val("llm_top_p", 0.90)),
        numCtx=int(_val("llm_num_ctx", 4096)),
        maxBullets=int(_val("max_bullets", 6)),
        chunkMaxChars=int(_val("chunk_max_chars", 700)),
        chunkOverlapChars=int(_val("chunk_overlap_chars", 120)),
        ocrPdfDpi=int(_val("ocr_pdf_dpi", 200)),
    )


def _build_branding(row: dict[str, Any]) -> BrandingSettings:
    return BrandingSettings(
        orgProfile=row.get("org_profile") or "vinhuni",
        orgName=row.get("org_name") or "Trường Đại học Vinh",
        orgShortName=row.get("org_short_name") or "ĐH Vinh",
        assistantDisplayName=row.get("assistant_display_name") or "KnowDesk AI",
        orgDomainConfig=row.get("org_domain_config") or {},
    )


def _to_system_settings_response(row: dict[str, Any]) -> SystemSettingsResponse:
    branding = _build_branding(row)
    return SystemSettingsResponse(
        dataSources=_build_connectors_status(branding.orgShortName),
        aiBehavior=AIBehaviorSettings(
            strictness=row["strictness"],
            tone=row["tone"],
            alwaysShowCitations=row["always_show_citations"],
        ),
        governance=GovernanceSettings(
            uploadPermission=row["upload_permission"],
            remindStaleDocuments=row["remind_stale_documents"],
        ),
        ragConfig=_build_rag_config(row),
        branding=branding,
    )


def to_user_response(row: dict[str, Any]) -> UserResponse:
    return UserResponse(
        id=row["id"],
        fullName=row["full_name"],
        initials=row["initials"],
        email=row["email"],
        title=row["title"],
        role=row["role_code"],
        roleLabel=row["role_label"],
        department=row["department"],
        departmentCode=row.get("department_code") or "",
        defaultScopeCode=row.get("default_scope_code") or "ALL",
        tokenVersion=int(row.get("token_version") or 1),
        status=row["status"],
        lastActive=format_last_active(row.get("last_active_at")),
        permissions=list(row.get("permissions") or []),
    )


class IdentityService:
    def __init__(self, repo: IdentityRepository, login_limiter: LoginRateLimiter | None = None):
        self.repo = repo
        self.login_limiter = login_limiter

    def authenticate(self, email: str, password: str, *, client_ip: str = "unknown") -> LoginResponse:
        if self.login_limiter is not None:
            decision = self.login_limiter.check(client_ip, email)
            if not decision.allowed:
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail=(
                        f"Bạn đã thử đăng nhập sai quá nhiều lần. "
                        f"Vui lòng thử lại sau {decision.retry_after_seconds} giây."
                    ),
                    headers={"Retry-After": str(decision.retry_after_seconds)},
                )

        row = self.repo.get_user_by_email(email)
        if not row:
            dummy_verify_password(password)
            password_ok = False
        else:
            password_ok = verify_password(password, row["password_hash"])

        if not row or not password_ok:
            if self.login_limiter is not None:
                after_fail = self.login_limiter.record_failure(client_ip, email)
                if not after_fail.allowed:
                    raise HTTPException(
                        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                        detail=(
                            f"Tài khoản tạm thời bị giới hạn đăng nhập do nhập sai nhiều lần. "
                            f"Vui lòng thử lại sau {after_fail.retry_after_seconds} giây."
                        ),
                        headers={"Retry-After": str(after_fail.retry_after_seconds)},
                    )
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Email hoặc mật khẩu chưa chính xác.",
            )
        if row["status"] != "ACTIVE":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Tài khoản này đang tạm khóa. Vui lòng liên hệ Quản trị viên.",
            )

        if self.login_limiter is not None:
            self.login_limiter.record_success(client_ip, email)

        self.repo.touch_last_active(row["id"])
        updated = self.repo.get_user_by_id(row["id"]) or row
        user_dto = to_user_response(updated)

        token = create_access_token(
            {
                "sub": user_dto.id,
                "email": user_dto.email,
                "full_name": user_dto.fullName,
                "role": user_dto.role,
                "department": user_dto.department,
                "department_code": user_dto.departmentCode,
                "default_scope_code": user_dto.defaultScopeCode,
                "token_version": user_dto.tokenVersion,
            }
        )
        return LoginResponse(accessToken=token, access_token=token, user=user_dto)

    def get_current_user(self, user_id: str, *, expected_token_version: int | None = None) -> UserResponse:
        row = self.repo.get_user_by_id(user_id)
        if not row:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Phiên đăng nhập không hợp lệ hoặc tài khoản không tồn tại.",
            )
        if row["status"] != "ACTIVE":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Tài khoản đã bị tạm khóa.",
            )
        current_tv = int(row.get("token_version") or 1)
        if expected_token_version is not None and int(expected_token_version) != current_tv:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Phiên đăng nhập đã hết hiệu lực do thay đổi quyền hoặc đơn vị. Vui lòng đăng nhập lại.",
            )
        return to_user_response(row)

    def get_internal_user(self, user_id: str) -> InternalUserInfo:
        row = self.repo.get_user_by_id(user_id)
        if not row:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
        return InternalUserInfo(
            id=row["id"],
            email=row["email"],
            fullName=row["full_name"],
            role=row["role_code"],
            department=row["department"],
            departmentCode=row.get("department_code") or "",
            defaultScopeCode=row.get("default_scope_code") or "ALL",
            tokenVersion=int(row.get("token_version") or 1),
            status=row["status"],
        )

    def list_users(self) -> list[UserResponse]:
        return [to_user_response(row) for row in self.repo.list_users()]

    def create_user(self, payload: CreateUserRequest) -> UserResponse:
        if self.repo.get_user_by_email(payload.email):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Email này đã tồn tại trong hệ thống.",
            )
        raw_password = payload.password or "Employee@123"
        resolved_title = payload.title.strip() or ROLE_LABELS.get(payload.role, "Cán bộ / Giảng viên")
        row = self.repo.create_user(
            email=payload.email,
            password_hash=hash_password(raw_password),
            full_name=payload.fullName,
            title=resolved_title,
            role_code=payload.role,
            department_name=payload.department,
        )
        return to_user_response(row)

    def update_user(self, user_id: str, payload: UpdateUserRequest) -> UserResponse:
        existing = self.repo.get_user_by_id(user_id)
        if not existing:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Không tìm thấy người dùng.",
            )
        if payload.email and payload.email.lower() != existing["email"].lower():
            duplicate = self.repo.get_user_by_email(payload.email)
            if duplicate and duplicate["id"] != user_id:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Email này đã được sử dụng bởi tài khoản khác.",
                )

        # Immediately invalidate old JWT sessions when role, department, status, or password changes!
        bump_tv = any(
            (
                payload.role is not None and payload.role != existing["role_code"],
                payload.department is not None and payload.department.strip() != existing["department"],
                payload.status is not None and payload.status != existing["status"],
                bool(payload.password),
            )
        )
        pw_hash = hash_password(payload.password) if payload.password else None
        updated = self.repo.update_user(
            user_id,
            full_name=payload.fullName,
            email=payload.email,
            title=payload.title,
            role_code=payload.role,
            department_name=payload.department,
            status=payload.status,
            password_hash=pw_hash,
            bump_token_version=bump_tv,
        )
        if not updated:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy người dùng.")
        return to_user_response(updated)

    def get_public_profile(self) -> BrandingSettings:
        row = self.repo.get_settings()
        return _build_branding(row)

    def get_settings(self) -> SystemSettingsResponse:
        row = self.repo.get_settings()
        return _to_system_settings_response(row)

    def update_settings(self, payload: UpdateSettingsRequest) -> SystemSettingsResponse:
        current = self.repo.get_settings()
        rag_cfg = payload.ragConfig if payload.ragConfig is not None else _build_rag_config(current)
        branding = payload.branding if payload.branding is not None else _build_branding(current)
        row = self.repo.update_settings(
            strictness=payload.aiBehavior.strictness,
            tone=payload.aiBehavior.tone,
            always_show_citations=payload.aiBehavior.alwaysShowCitations,
            upload_permission=payload.governance.uploadPermission,
            remind_stale_documents=payload.governance.remindStaleDocuments,
            retrieval_top_k=rag_cfg.topK,
            retrieval_score_threshold=rag_cfg.scoreThreshold,
            relative_score_ratio=rag_cfg.relativeScoreRatio,
            max_context_chunks=rag_cfg.maxContextChunks,
            max_citations=rag_cfg.maxCitations,
            llm_temperature=rag_cfg.temperature,
            llm_top_p=rag_cfg.topP,
            llm_num_ctx=rag_cfg.numCtx,
            max_bullets=rag_cfg.maxBullets,
            chunk_max_chars=rag_cfg.chunkMaxChars,
            chunk_overlap_chars=rag_cfg.chunkOverlapChars,
            ocr_pdf_dpi=rag_cfg.ocrPdfDpi,
            org_profile=branding.orgProfile,
            org_name=branding.orgName,
            org_short_name=branding.orgShortName,
            assistant_display_name=branding.assistantDisplayName,
            org_domain_config=branding.orgDomainConfig,
        )
        return _to_system_settings_response(row)

    def get_internal_settings(self) -> InternalSettingsResponse:
        row = self.repo.get_settings()
        return InternalSettingsResponse(
            aiBehavior=AIBehaviorSettings(
                strictness=row["strictness"],
                tone=row["tone"],
                alwaysShowCitations=row["always_show_citations"],
            ),
            governance=GovernanceSettings(
                uploadPermission=row["upload_permission"],
                remindStaleDocuments=row["remind_stale_documents"],
            ),
            ragConfig=_build_rag_config(row),
            branding=_build_branding(row),
        )

    def get_stats(self) -> UserStatsResponse:
        stats = self.repo.get_stats()
        return UserStatsResponse(
            totalUsers=stats["total_users"],
            activeUsersCount=stats["active_users_count"],
            managerCount=stats["manager_count"],
        )
