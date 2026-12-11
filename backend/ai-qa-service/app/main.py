from fastapi import Depends, FastAPI, Header, HTTPException, status
import httpx
import jwt

from app.core.config import get_settings
from app.schemas.qa import AskRequest, AskResponse
from app.services.rag_service import AuthUser, RagOrchestrator, check_ollama_status

app = FastAPI(title="KnowDesk AI — AI/QA Service", version="1.0.0")


def get_current_user(authorization: str | None = Header(default=None)) -> AuthUser:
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
    return AuthUser(
        id=str(sub),
        email=str(claims.get("email", "")),
        full_name=str(claims.get("full_name", "")),
        role=str(claims.get("role", "EMPLOYEE")),
        department=str(claims.get("department", "")),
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
    current_user: AuthUser = Depends(get_current_user),
):
    orchestrator = RagOrchestrator()
    return await orchestrator.ask(
        question=payload.question.strip(),
        conversation_id=payload.conversation_id,
        user=current_user,
    )
