import asyncio
from typing import Any
from fastapi import FastAPI, Header, HTTPException, Request, Response, status
from fastapi.middleware.cors import CORSMiddleware
import httpx
import jwt

from app.core.config import get_settings

settings = get_settings()

app = FastAPI(title="KnowDesk AI — API Gateway", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

HOP_BY_HOP_HEADERS = {
    "connection",
    "keep-alive",
    "proxy-authenticate",
    "proxy-authorization",
    "te",
    "trailers",
    "transfer-encoding",
    "upgrade",
    "host",
    "content-length",
    "x-internal-token",
}


def sanitize_forward_headers(headers: Any) -> dict[str, str]:
    cleaned: dict[str, str] = {}
    for key, val in headers.items():
        lower = key.lower()
        if lower in HOP_BY_HOP_HEADERS or lower.startswith("x-user-"):
            continue
        cleaned[key] = val
    return cleaned


def resolve_upstream(path: str) -> tuple[str, float]:
    if path.startswith(("/api/auth", "/api/users", "/api/settings")):
        return settings.identity_service_url, 30.0
    if path.startswith("/api/documents"):
        return settings.document_service_url, 240.0
    if path.startswith("/api/qa"):
        return settings.ai_qa_service_url, 300.0
    if path.startswith("/api/conversations"):
        return settings.conversation_service_url, 30.0
    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Endpoint không tồn tại.")


def verify_bearer_jwt(authorization: str | None) -> dict[str, Any]:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Vui lòng đăng nhập để tiếp tục.",
        )
    token = authorization.split(" ", 1)[1].strip()
    try:
        return jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
    except jwt.PyJWTError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Phiên đăng nhập không hợp lệ hoặc đã hết hạn.",
        )


async def _check_one_health(client: httpx.AsyncClient, name: str, url: str) -> tuple[str, dict[str, Any]]:
    try:
        resp = await client.get(f"{url.rstrip('/')}/health")
        body = resp.json() if resp.headers.get("content-type", "").startswith("application/json") else {}
        return name, {
            "status": "ok" if resp.status_code == 200 else "unhealthy",
            "httpStatus": resp.status_code,
            **({k: v for k, v in body.items() if k not in {"status", "service"}}),
        }
    except Exception as exc:
        return name, {"status": "unreachable", "error": str(exc)}


@app.get("/health", tags=["health"])
@app.get("/api/health", tags=["health"])
async def health():
    targets = [
        ("identity-service", settings.identity_service_url),
        ("document-service", settings.document_service_url),
        ("processing-service", settings.processing_service_url),
        ("ocr-service", settings.ocr_service_url),
        ("embedding-service", settings.embedding_service_url),
        ("retrieval-service", settings.retrieval_service_url),
        ("ai-qa-service", settings.ai_qa_service_url),
        ("conversation-service", settings.conversation_service_url),
    ]
    async with httpx.AsyncClient(timeout=4.0) as client:
        results = await asyncio.gather(*(_check_one_health(client, n, u) for n, u in targets))

    services_map = dict(results)
    all_ok = all(info["status"] == "ok" for info in services_map.values())
    return {
        "status": "ok" if all_ok else "degraded",
        "service": "api-gateway",
        "services": services_map,
    }


@app.get("/api/metrics", tags=["metrics"])
async def get_metrics(authorization: str | None = Header(default=None)):
    verify_bearer_jwt(authorization)
    internal_headers = {"X-Internal-Token": settings.internal_service_token}

    async with httpx.AsyncClient(timeout=5.0) as client:
        doc_req = client.get(f"{settings.document_service_url.rstrip('/')}/internal/stats", headers=internal_headers)
        user_req = client.get(f"{settings.identity_service_url.rstrip('/')}/internal/stats", headers=internal_headers)
        conv_req = client.get(f"{settings.conversation_service_url.rstrip('/')}/internal/stats", headers=internal_headers)
        doc_res, user_res, conv_res = await asyncio.gather(doc_req, user_req, conv_req, return_exceptions=True)

    doc_ok = isinstance(doc_res, httpx.Response) and doc_res.status_code == 200
    user_ok = isinstance(user_res, httpx.Response) and user_res.status_code == 200
    conv_ok = isinstance(conv_res, httpx.Response) and conv_res.status_code == 200
    doc_data = doc_res.json() if doc_ok else {}
    user_data = user_res.json() if user_ok else {}
    conv_data = conv_res.json() if conv_ok else {}

    ok_count = sum((doc_ok, user_ok, conv_ok))
    metrics_status = "ok" if ok_count == 3 else ("error" if ok_count == 0 else "partial")

    return {
        "metricsStatus": metrics_status,
        "indexedCount": doc_data.get("indexedCount", 0) if doc_ok else None,
        "processingCount": doc_data.get("processingCount", 0) if doc_ok else None,
        "failedCount": doc_data.get("failedCount", 0) if doc_ok else None,
        "totalDocuments": doc_data.get("totalDocuments", 0) if doc_ok else None,
        "needsReviewCount": doc_data.get("needsReviewCount", 0) if doc_ok else None,
        "conflictCount": doc_data.get("conflictCount", 0) if doc_ok else None,
        "revokedCount": doc_data.get("revokedCount", 0) if doc_ok else None,
        "totalAnsweredCount": conv_data.get("totalAnsweredCount", 0) if conv_ok else None,
        "totalTurns": conv_data.get("totalTurns", 0) if conv_ok else None,
        "verifiedAnsweredCount": conv_data.get("verifiedAnsweredCount", 0) if conv_ok else None,
        "refusedCount": conv_data.get("refusedCount", 0) if conv_ok else None,
        "errorCount": conv_data.get("errorCount", 0) if conv_ok else None,
        "citedTurnsCount": conv_data.get("citedTurnsCount", 0) if conv_ok else None,
        "satisfactionRate": conv_data.get("satisfactionRate") if conv_ok else None,
        "feedbackCount": conv_data.get("feedbackCount", 0) if conv_ok else None,
        "positiveFeedbackCount": conv_data.get("positiveFeedbackCount", 0) if conv_ok else None,
        "negativeFeedbackCount": conv_data.get("negativeFeedbackCount", 0) if conv_ok else None,
        "uniqueFeedbackUsersCount": conv_data.get("uniqueFeedbackUsersCount", 0) if conv_ok else None,
        "activeUsersCount": user_data.get("activeUsersCount", 0) if user_ok else None,
        "totalUsers": user_data.get("totalUsers", 0) if user_ok else None,
        "managerCount": user_data.get("managerCount", 0) if user_ok else None,
    }


@app.api_route("/api/{rest:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"])
async def proxy_api(rest: str, request: Request):
    path = f"/api/{rest}"
    base_url, timeout_s = resolve_upstream(path)
    target_url = f"{base_url.rstrip('/')}{path}"
    if request.url.query:
        target_url = f"{target_url}?{request.url.query}"

    body = await request.body()
    forward_headers = sanitize_forward_headers(request.headers)

    try:
        async with httpx.AsyncClient(timeout=timeout_s) as client:
            upstream_resp = await client.request(
                method=request.method,
                url=target_url,
                headers=forward_headers,
                content=body,
            )
    except httpx.ConnectError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Dịch vụ xử lý yêu cầu hiện tạm thời không khả dụng. Vui lòng thử lại sau.",
        )
    except httpx.TimeoutException:
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail="Yêu cầu mất quá nhiều thời gian xử lý. Vui lòng thử lại.",
        )

    response_headers = {
        k: v
        for k, v in upstream_resp.headers.items()
        if k.lower() not in {"content-encoding", "transfer-encoding", "connection", "content-length"}
    }
    return Response(
        content=upstream_resp.content,
        status_code=upstream_resp.status_code,
        headers=response_headers,
        media_type=upstream_resp.headers.get("content-type"),
    )
