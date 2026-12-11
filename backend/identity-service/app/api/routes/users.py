from fastapi import APIRouter, Depends

from app.api.dependencies import get_identity_service, require_roles
from app.schemas.identity import CreateUserRequest, UpdateUserRequest, UserResponse
from app.services.identity_service import IdentityService

router = APIRouter(prefix="/api/users", tags=["users"])


@router.get("", response_model=list[UserResponse])
def list_users(
    _: UserResponse = Depends(require_roles("ADMIN")),
    service: IdentityService = Depends(get_identity_service),
):
    return service.list_users()


@router.post("", response_model=UserResponse, status_code=201)
def create_user(
    payload: CreateUserRequest,
    _: UserResponse = Depends(require_roles("ADMIN")),
    service: IdentityService = Depends(get_identity_service),
):
    return service.create_user(payload)


@router.put("/{user_id}", response_model=UserResponse)
def update_user(
    user_id: str,
    payload: UpdateUserRequest,
    _: UserResponse = Depends(require_roles("ADMIN")),
    service: IdentityService = Depends(get_identity_service),
):
    return service.update_user(user_id, payload)
