from typing import Any
from fastapi import HTTPException, status

from app.core.security import create_access_token, hash_password, verify_password
from app.repositories.identity_repository import IdentityRepository
from app.schemas.identity import (
    AIBehaviorSettings,
    CreateUserRequest,
    DataSourceItem,
    GovernanceSettings,
    InternalSettingsResponse,
    LoginResponse,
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
    "EMPLOYEE": "Nhân viên",
}

EXTERNAL_CONNECTORS_STATUS = [
    DataSourceItem(
        id="src-gdrive",
        name="Google Drive công ty",
        icon="cloud_done",
        available=False,
        connected=False,
        autoSync=False,
        statusLabel="Chưa khả dụng",
        description="Tích hợp đồng bộ tự động Google Drive chưa khả dụng trong phiên bản đồ án. Vui lòng tải file trực tiếp tại mục Quản lý tài liệu.",
    ),
    DataSourceItem(
        id="src-notion",
        name="Trang Notion nội bộ",
        icon="article",
        available=False,
        connected=False,
        autoSync=False,
        statusLabel="Chưa khả dụng",
        description="Tích hợp đồng bộ không gian Notion nội bộ chưa khả dụng trong phiên bản đồ án.",
    ),
    DataSourceItem(
        id="src-web",
        name="Website & Trung tâm trợ giúp",
        icon="language",
        available=False,
        connected=False,
        autoSync=False,
        statusLabel="Chưa khả dụng",
        description="Thu thập nội dung tự động từ trang hỗ trợ công khai chưa khả dụng.",
    ),
]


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
        status=row["status"],
        lastActive=format_last_active(row.get("last_active_at")),
        permissions=list(row.get("permissions") or []),
    )


class IdentityService:
    def __init__(self, repo: IdentityRepository):
        self.repo = repo

    def authenticate(self, email: str, password: str) -> LoginResponse:
        row = self.repo.get_user_by_email(email)
        if not row or not verify_password(password, row["password_hash"]):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Email hoặc mật khẩu chưa chính xác.",
            )
        if row["status"] != "ACTIVE":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Tài khoản này đang tạm khóa. Vui lòng liên hệ Quản trị viên.",
            )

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
            }
        )
        return LoginResponse(accessToken=token, access_token=token, user=user_dto)

    def get_current_user(self, user_id: str) -> UserResponse:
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
        return to_user_response(row)

    def list_users(self) -> list[UserResponse]:
        return [to_user_response(row) for row in self.repo.list_users()]

    def create_user(self, payload: CreateUserRequest) -> UserResponse:
        if self.repo.get_user_by_email(payload.email):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Email này đã tồn tại trong hệ thống.",
            )
        raw_password = payload.password or "Employee@123"
        resolved_title = payload.title.strip() or ROLE_LABELS.get(payload.role, "Nhân viên")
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
        )
        if not updated:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy người dùng.")
        return to_user_response(updated)

    def get_settings(self) -> SystemSettingsResponse:
        row = self.repo.get_settings()
        return SystemSettingsResponse(
            dataSources=EXTERNAL_CONNECTORS_STATUS,
            aiBehavior=AIBehaviorSettings(
                strictness=row["strictness"],
                tone=row["tone"],
                alwaysShowCitations=row["always_show_citations"],
            ),
            governance=GovernanceSettings(
                uploadPermission=row["upload_permission"],
                remindStaleDocuments=row["remind_stale_documents"],
            ),
        )

    def update_settings(self, payload: UpdateSettingsRequest) -> SystemSettingsResponse:
        row = self.repo.update_settings(
            strictness=payload.aiBehavior.strictness,
            tone=payload.aiBehavior.tone,
            always_show_citations=payload.aiBehavior.alwaysShowCitations,
            upload_permission=payload.governance.uploadPermission,
            remind_stale_documents=payload.governance.remindStaleDocuments,
        )
        return SystemSettingsResponse(
            dataSources=EXTERNAL_CONNECTORS_STATUS,
            aiBehavior=AIBehaviorSettings(
                strictness=row["strictness"],
                tone=row["tone"],
                alwaysShowCitations=row["always_show_citations"],
            ),
            governance=GovernanceSettings(
                uploadPermission=row["upload_permission"],
                remindStaleDocuments=row["remind_stale_documents"],
            ),
        )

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
        )

    def get_stats(self) -> UserStatsResponse:
        stats = self.repo.get_stats()
        return UserStatsResponse(
            totalUsers=stats["total_users"],
            activeUsersCount=stats["active_users_count"],
            managerCount=stats["manager_count"],
        )
