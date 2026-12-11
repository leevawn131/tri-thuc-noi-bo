from datetime import datetime
from typing import Literal
from pydantic import BaseModel, EmailStr, Field


RoleCode = Literal["ADMIN", "KNOWLEDGE_MANAGER", "EMPLOYEE"]
UserStatus = Literal["ACTIVE", "INACTIVE"]


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1)


class UserResponse(BaseModel):
    id: str
    fullName: str
    initials: str
    email: str
    title: str
    role: RoleCode
    roleLabel: str
    department: str
    status: UserStatus
    lastActive: str
    permissions: list[str] = []


class LoginResponse(BaseModel):
    accessToken: str
    access_token: str
    tokenType: str = "bearer"
    user: UserResponse


class CreateUserRequest(BaseModel):
    fullName: str = Field(min_length=2, max_length=120)
    email: EmailStr
    title: str = Field(default="", max_length=120)
    role: RoleCode = "EMPLOYEE"
    department: str = Field(default="CSKH", min_length=1, max_length=80)
    password: str | None = Field(default=None, min_length=6, max_length=128)


class UpdateUserRequest(BaseModel):
    fullName: str | None = Field(default=None, min_length=2, max_length=120)
    email: EmailStr | None = None
    title: str | None = Field(default=None, max_length=120)
    role: RoleCode | None = None
    department: str | None = Field(default=None, min_length=1, max_length=80)
    status: UserStatus | None = None
    password: str | None = Field(default=None, min_length=6, max_length=128)


class DataSourceItem(BaseModel):
    id: str
    name: str
    icon: str
    available: bool = False
    connected: bool = False
    autoSync: bool = False
    statusLabel: str
    pathLabel: str = ""
    pathValue: str = ""
    lastSynced: str = ""
    description: str


class AIBehaviorSettings(BaseModel):
    strictness: Literal["strict", "flexible"] = "strict"
    tone: Literal["friendly", "concise", "formal"] = "friendly"
    alwaysShowCitations: bool = True


class GovernanceSettings(BaseModel):
    uploadPermission: Literal["leaders", "all"] = "leaders"
    remindStaleDocuments: bool = True


class SystemSettingsResponse(BaseModel):
    dataSources: list[DataSourceItem]
    aiBehavior: AIBehaviorSettings
    governance: GovernanceSettings


class UpdateSettingsRequest(BaseModel):
    dataSources: list[DataSourceItem] | None = None
    aiBehavior: AIBehaviorSettings
    governance: GovernanceSettings


class InternalSettingsResponse(BaseModel):
    aiBehavior: AIBehaviorSettings
    governance: GovernanceSettings


class UserStatsResponse(BaseModel):
    totalUsers: int
    activeUsersCount: int
    managerCount: int


def format_last_active(last_active_at: datetime | None) -> str:
    if last_active_at is None:
        return "Chưa đăng nhập"
    now = datetime.now(last_active_at.tzinfo)
    diff_seconds = max(0, int((now - last_active_at).total_seconds()))
    if diff_seconds < 120:
        return "Vừa hoạt động"
    if diff_seconds < 3600:
        return f"{diff_seconds // 60} phút trước"
    if diff_seconds < 86400:
        return f"{diff_seconds // 3600} giờ trước"
    return last_active_at.strftime("%d/%m/%Y")
