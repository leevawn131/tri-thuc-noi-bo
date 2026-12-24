from dataclasses import dataclass
from fastapi import Depends, FastAPI, Header, HTTPException, status
import httpx
import jwt

from app.core.config import get_settings
from app.schemas.qa import AskRequest, AskResponse
from app.services.rag_service import RagOrchestrator, check_ollama_status

app = FastAPI(title="KnowDesk AI — AI/QA Service", version="1.0.0")


@dataclass
class LiveAuthUser:
    id: str
    email: str
    full_name: str
    role: str
    department: str
    department_code: str = ""


async def get_current_user(authorization: str | None = Header(default=None)) -> LiveAuthUser:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Vui lòng đăng nhập để đặt câu hỏi.",
        )
    token = authorization.split(" ", 1)[1].strip()
    settings = get_settings()
    try:
        claims = jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
    except jwt.PyJWTError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Phiên đăng nhập không hợp lệ hoặc đã hết hạn.",
        )
    sub = claims.get("sub")
    if not sub:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token không hợp lệ.")

    # Verify live status, role, department code, and token_version against identity-service
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            r = await client.get(
                f"{settings.identity_service_url.rstrip('/')}/internal/users/{sub}",
                headers={"X-Internal-Token": settings.internal_service_token},
            )
        if r.status_code == 404:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Tài khoản không tồn tại.")
        r.raise_for_status()
        live = r.json()
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Không thể xác minh quyền tài khoản hiện tại.",
        )

    if live.get("status") != "ACTIVE":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Tài khoản đã bị tạm khóa.")
    claim_tv = claims.get("token_version")
    if claim_tv is not None and int(claim_tv) != int(live.get("tokenVersion") or 1):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Phiên đăng nhập đã hết hiệu lực do thay đổi quyền hoặc đơn vị. Vui lòng đăng nhập lại.",
        )

    return LiveAuthUser(
        id=str(live["id"]),
        email=str(live.get("email", "")),
        full_name=str(live.get("fullName", "")),
        role=str(live.get("role", "EMPLOYEE")),
        department=str(live.get("department", "")),
        department_code=str(live.get("departmentCode", "")),
    )


@app.get("/health", tags=["health"])
async def health():
    settings = get_settings()
    deps: dict[str, str] = {}
    async with httpx.AsyncClient(timeout=3.0) as client:
        for name, url in (
            ("embedding-service", settings.embedding_service_url),
            ("retrieval-service", settings.retrieval_service_url),
            ("conversation-service", settings.conversation_service_url),
        ):
            try:
                r = await client.get(f"{url.rstrip('/')}/health")
                deps[name] = "ok" if r.status_code == 200 else f"http-{r.status_code}"
            except Exception:
                deps[name] = "unreachable"

    ollama_info = await check_ollama_status()
    return {
        "status": "ok" if all(v == "ok" for v in deps.values()) else "degraded",
        "service": "ai-qa-service",
        "dependencies": deps,
        "ollama": ollama_info,
    }


@app.post("/api/qa/ask", response_model=AskResponse)
async def ask_question(
    payload: AskRequest,
    current_user: LiveAuthUser = Depends(get_current_user),
):
    orchestrator = RagOrchestrator()
    return await orchestrator.ask(
        question=payload.question.strip(),
        conversation_id=payload.conversation_id,
        user=current_user,
        as_of=payload.as_of,
    )
