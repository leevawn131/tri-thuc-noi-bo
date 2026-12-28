from fastapi import APIRouter, Depends

from app.api.dependencies import get_identity_service, require_roles, verify_internal_token
from app.schemas.identity import CreateUserRequest, InternalUserInfo, UpdateUserRequest, UserResponse
from app.services.identity_service import IdentityService

router = APIRouter(tags=["users"])


@router.get("/api/users", response_model=list[UserResponse])
def list_users(
    _: UserResponse = Depends(require_roles("ADMIN")),
    service: IdentityService = Depends(get_identity_service),
):
    return service.list_users()


@router.post("/api/users", response_model=UserResponse, status_code=201)
def create_user(
    payload: CreateUserRequest,
    _: UserResponse = Depends(require_roles("ADMIN")),
    service: IdentityService = Depends(get_identity_service),
):
    return service.create_user(payload)


@router.put("/api/users/{user_id}", response_model=UserResponse)
def update_user(
    user_id: str,
    payload: UpdateUserRequest,
    _: UserResponse = Depends(require_roles("ADMIN")),
    service: IdentityService = Depends(get_identity_service),
):
    return service.update_user(user_id, payload)


@router.get(
    "/internal/users/{user_id}",
    response_model=InternalUserInfo,
    dependencies=[Depends(verify_internal_token)],
)
def get_internal_user(
    user_id: str,
    service: IdentityService = Depends(get_identity_service),
):
    return service.get_internal_user(user_id)
