from datetime import datetime
from typing import Any, Literal
from pydantic import BaseModel, EmailStr, Field, model_validator


RoleCode = Literal["ADMIN", "KNOWLEDGE_MANAGER", "EMPLOYEE"]
UserStatus = Literal["ACTIVE", "INACTIVE"]
OrgProfileCode = Literal["vinhuni", "enterprise"]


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
    departmentCode: str = ""
    defaultScopeCode: str = "ALL"
    tokenVersion: int = 1
    status: UserStatus
    lastActive: str
    permissions: list[str] = []


class InternalUserInfo(BaseModel):
    id: str
    email: str
    fullName: str
    role: RoleCode
    department: str
    departmentCode: str = ""
    defaultScopeCode: str = "ALL"
    tokenVersion: int = 1
    status: UserStatus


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
    department: str = Field(default="Phòng Đào tạo", min_length=1, max_length=80)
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


class BrandingSettings(BaseModel):
    orgProfile: OrgProfileCode = "vinhuni"
    orgName: str = "Trường Đại học Vinh"
    orgShortName: str = "ĐH Vinh"
    assistantDisplayName: str = "KnowDesk AI"
    orgDomainConfig: dict[str, Any] = Field(default_factory=dict)


class RagConfigSettings(BaseModel):
    """Fine-grained RAG pipeline parameters persisted in system settings."""

    topK: int = Field(default=5, ge=1, le=20)
    scoreThreshold: float = Field(default=0.30, ge=0.0, le=0.95)
    relativeScoreRatio: float = Field(default=0.72, ge=0.0, le=1.0)
    maxContextChunks: int = Field(default=3, ge=1, le=10)
    maxCitations: int = Field(default=3, ge=1, le=10)
    temperature: float = Field(default=0.10, ge=0.0, le=1.0)
    topP: float = Field(default=0.90, ge=0.1, le=1.0)
    numCtx: int = Field(default=4096, ge=1024, le=32768)
    maxBullets: int = Field(default=6, ge=1, le=12)
    chunkMaxChars: int = Field(default=700, ge=200, le=3000)
    chunkOverlapChars: int = Field(default=120, ge=0, le=1000)
    ocrPdfDpi: int = Field(default=200, ge=100, le=400)

    @model_validator(mode="after")
    def validate_chunk_overlap(self) -> "RagConfigSettings":
        if self.chunkOverlapChars >= self.chunkMaxChars:
            raise ValueError(
                "Độ gối đầu đoạn (chunkOverlapChars) phải nhỏ hơn độ dài tối đa của mỗi đoạn (chunkMaxChars)."
            )
        return self


class SystemSettingsResponse(BaseModel):
    dataSources: list[DataSourceItem]
    aiBehavior: AIBehaviorSettings
    governance: GovernanceSettings
    ragConfig: RagConfigSettings = Field(default_factory=RagConfigSettings)
    branding: BrandingSettings = Field(default_factory=BrandingSettings)


class UpdateSettingsRequest(BaseModel):
    dataSources: list[DataSourceItem] | None = None
    aiBehavior: AIBehaviorSettings
    governance: GovernanceSettings
    ragConfig: RagConfigSettings | None = None
    branding: BrandingSettings | None = None


class InternalSettingsResponse(BaseModel):
    aiBehavior: AIBehaviorSettings
    governance: GovernanceSettings
    ragConfig: RagConfigSettings = Field(default_factory=RagConfigSettings)
    branding: BrandingSettings = Field(default_factory=BrandingSettings)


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
