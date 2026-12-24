from fastapi import APIRouter, Depends, HTTPException, status

from app.api.dependencies import get_identity_service, require_roles, verify_internal_token
from app.schemas.identity import (
    BrandingSettings,
    InternalSettingsResponse,
    SystemSettingsResponse,
    UpdateSettingsRequest,
    UserResponse,
    UserStatsResponse,
)
from app.services.identity_service import IdentityService

router = APIRouter(tags=["settings"])


@router.get("/api/settings/public-profile", response_model=BrandingSettings)
def get_public_profile(service: IdentityService = Depends(get_identity_service)):
    return service.get_public_profile()


@router.get("/api/settings", response_model=SystemSettingsResponse)
def get_settings(
    _: UserResponse = Depends(require_roles("ADMIN", "KNOWLEDGE_MANAGER")),
    service: IdentityService = Depends(get_identity_service),
):
    return service.get_settings()


@router.put("/api/settings", response_model=SystemSettingsResponse)
def update_settings(
    payload: UpdateSettingsRequest,
    _: UserResponse = Depends(require_roles("ADMIN", "KNOWLEDGE_MANAGER")),
    service: IdentityService = Depends(get_identity_service),
):
    return service.update_settings(payload)


@router.post("/api/settings/data-sources/{source_id}/sync")
def sync_data_source(
    source_id: str,
    _: UserResponse = Depends(require_roles("ADMIN", "KNOWLEDGE_MANAGER")),
):
    raise HTTPException(
        status_code=status.HTTP_501_NOT_IMPLEMENTED,
        detail=f"Kết nối đồng bộ nguồn ngoài ({source_id}) chưa khả dụng trong phiên bản đồ án. Vui lòng tải file trực tiếp tại mục Quản lý tài liệu.",
    )


@router.get(
    "/internal/settings",
    response_model=InternalSettingsResponse,
    dependencies=[Depends(verify_internal_token)],
)
def get_internal_settings(service: IdentityService = Depends(get_identity_service)):
    return service.get_internal_settings()


@router.get(
    "/internal/stats",
    response_model=UserStatsResponse,
    dependencies=[Depends(verify_internal_token)],
)
def get_internal_stats(service: IdentityService = Depends(get_identity_service)):
    return service.get_stats()
