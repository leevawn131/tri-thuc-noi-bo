from fastapi import APIRouter, Depends, Request

from app.api.dependencies import get_current_user, get_identity_service
from app.schemas.identity import LoginRequest, LoginResponse, UserResponse
from app.services.identity_service import IdentityService

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _extract_client_ip(request: Request) -> str:
    real_ip = request.headers.get("x-real-ip", "").strip()
    if real_ip:
        return real_ip
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


@router.post("/login", response_model=LoginResponse)
def login(
    payload: LoginRequest,
    request: Request,
    service: IdentityService = Depends(get_identity_service),
):
    return service.authenticate(payload.email, payload.password, client_ip=_extract_client_ip(request))


@router.post("/logout")
def logout():
    return {"loggedOut": True}


@router.get("/me", response_model=UserResponse)
def me(current_user: UserResponse = Depends(get_current_user)):
    return current_user
