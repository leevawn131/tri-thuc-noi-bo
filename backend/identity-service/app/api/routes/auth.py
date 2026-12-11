from fastapi import APIRouter, Depends

from app.api.dependencies import get_current_user, get_identity_service
from app.schemas.identity import LoginRequest, LoginResponse, UserResponse
from app.services.identity_service import IdentityService

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/login", response_model=LoginResponse)
def login(
    payload: LoginRequest,
    service: IdentityService = Depends(get_identity_service),
):
    return service.authenticate(payload.email, payload.password)


@router.post("/logout")
def logout():
    return {"loggedOut": True}


@router.get("/me", response_model=UserResponse)
def me(current_user: UserResponse = Depends(get_current_user)):
    return current_user
