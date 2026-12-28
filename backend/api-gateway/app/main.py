import asyncio
import json
from typing import Any
from fastapi import FastAPI, Header, HTTPException, Request, Response, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
import httpx
import jwt

from app.core.config import get_settings
from app.core.security import (
    AUTH_COOKIE_NAME,
    CSRF_COOKIE_NAME,
    CSRF_HEADER_NAME,
    STATE_CHANGING_METHODS,
    SlidingWindowRateLimiter,
    build_security_headers,
    extract_client_ip,
    generate_csrf_token,
    has_bearer_auth,
    is_origin_allowed,
    verify_csrf_double_submit,
)

settings = get_settings()

app = FastAPI(title="KnowDesk AI — API Gateway", version="1.0.0")

login_rate_limiter = SlidingWindowRateLimiter(
    max_requests=settings.gateway_login_rate_limit_per_minute,
    window_seconds=60,
)
api_rate_limiter = SlidingWindowRateLimiter(
    max_requests=settings.gateway_api_rate_limit_per_minute,
    window_seconds=60,
)

ALLOWED_CORS_METHODS = ["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"]
ALLOWED_CORS_HEADERS = ["Authorization", "Content-Type", "X-CSRF-Token", "Accept"]


@app.middleware("http")
async def security_and_csrf_middleware(request: Request, call_next):
    path = request.url.path
    method = request.method.upper()
    client_ip = extract_client_ip(
        request.client.host if request.client else None,
        request.headers.get("x-forwarded-for"),
        trust_proxy=settings.trust_proxy_headers,
    )

    def _apply_headers(resp: Response) -> Response:
        for header_name, header_val in build_security_headers(path=path).items():
            resp.headers.setdefault(header_name, header_val)
        return resp

    if method != "OPTIONS" and path.startswith("/api/") and path != "/api/health":
        if path == "/api/auth/login" and method == "POST":
            allowed, retry_after = login_rate_limiter.allow(client_ip)
            if not allowed:
                return _apply_headers(
                    JSONResponse(
                        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                        content={"detail": "Quá nhiều yêu cầu đăng nhập. Vui lòng thử lại sau."},
                        headers={"Retry-After": str(retry_after)},
                    )
                )
        else:
            allowed, retry_after = api_rate_limiter.allow(client_ip)
            if not allowed:
                return _apply_headers(
                    JSONResponse(
                        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                        content={"detail": "Quá nhiều yêu cầu trong thời gian ngắn. Vui lòng thử lại sau."},
                        headers={"Retry-After": str(retry_after)},
                    )
                )

    if method in STATE_CHANGING_METHODS and path.startswith("/api/"):
        if not is_origin_allowed(
            request.headers.get("origin"),
            request.headers.get("referer"),
            settings.cors_origin_list,
        ):
            return _apply_headers(
                JSONResponse(
                    status_code=status.HTTP_403_FORBIDDEN,
                    content={"detail": "Nguồn yêu cầu (Origin/Referer) không được phép."},
                )
            )

        is_login = path == "/api/auth/login"
        auth_cookie = request.cookies.get(AUTH_COOKIE_NAME)
        using_cookie_auth = bool(auth_cookie) and not has_bearer_auth(request.headers.get("authorization"))
        if using_cookie_auth and not is_login:
            if not verify_csrf_double_submit(
                request.cookies.get(CSRF_COOKIE_NAME),
                request.headers.get(CSRF_HEADER_NAME),
            ):
                return _apply_headers(
                    JSONResponse(
                        status_code=status.HTTP_403_FORBIDDEN,
                        content={"detail": "Yêu cầu bị từ chối do thiếu hoặc sai mã chống CSRF."},
                    )
                )

    response = await call_next(request)
    return _apply_headers(response)


# Add CORSMiddleware AFTER the HTTP security middleware so CORS headers are applied
# even on early 403/429 responses from the security middleware.
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=ALLOWED_CORS_METHODS,
    allow_headers=ALLOWED_CORS_HEADERS,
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
    "cookie",
    "x-internal-token",
    "x-real-ip",
    "x-forwarded-for",
    "x-csrf-token",
}


def sanitize_forward_headers(headers: Any, *, client_ip: str | None = None, bearer_token: str | None = None) -> dict[str, str]:
    cleaned: dict[str, str] = {}
    has_auth = False
    for key, val in headers.items():
        lower = key.lower()
        if lower in HOP_BY_HOP_HEADERS or lower.startswith("x-user-"):
            continue
        if lower == "authorization":
            has_auth = True
        cleaned[key] = val
    if not has_auth and bearer_token:
        cleaned["Authorization"] = f"Bearer {bearer_token}"
    if client_ip:
        cleaned["X-Real-IP"] = client_ip
    return cleaned


def _resolve_authorization(request: Request) -> str | None:
    auth_header = request.headers.get("authorization")
    if has_bearer_auth(auth_header):
        return auth_header
    cookie_token = request.cookies.get(AUTH_COOKIE_NAME)
    if cookie_token:
        return f"Bearer {cookie_token}"
    return None


def _set_auth_cookies(response: Response, access_token: str) -> None:
    max_age = settings.auth_cookie_max_age_seconds
    response.set_cookie(
        key=AUTH_COOKIE_NAME,
        value=access_token,
        max_age=max_age,
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
        path="/",
    )
    response.set_cookie(
        key=CSRF_COOKIE_NAME,
        value=generate_csrf_token(),
        max_age=max_age,
        httponly=False,
        samesite="lax",
        secure=settings.cookie_secure,
        path="/",
    )


def _clear_auth_cookies(response: Response) -> None:
    response.delete_cookie(
        key=AUTH_COOKIE_NAME,
        path="/",
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
    )
    response.delete_cookie(
        key=CSRF_COOKIE_NAME,
        path="/",
        httponly=False,
        samesite="lax",
        secure=settings.cookie_secure,
    )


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


async def collect_metrics(authorization: str | None) -> dict[str, Any]:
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


@app.get("/api/metrics", tags=["metrics"])
async def get_metrics(request: Request, authorization: str | None = Header(default=None)):
    resolved_auth = authorization if has_bearer_auth(authorization) else _resolve_authorization(request)
    return await collect_metrics(resolved_auth)


@app.api_route("/api/{rest:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"])
async def proxy_api(rest: str, request: Request):
    path = f"/api/{rest}"
    base_url, timeout_s = resolve_upstream(path)
    target_url = f"{base_url.rstrip('/')}{path}"
    if request.url.query:
        target_url = f"{target_url}?{request.url.query}"

    body = await request.body()
    client_ip = extract_client_ip(
        request.client.host if request.client else None,
        request.headers.get("x-forwarded-for"),
        trust_proxy=settings.trust_proxy_headers,
    )
    cookie_token = request.cookies.get(AUTH_COOKIE_NAME)
    forward_headers = sanitize_forward_headers(
        request.headers,
        client_ip=client_ip,
        bearer_token=cookie_token,
    )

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
        if k.lower() not in {"content-encoding", "transfer-encoding", "connection", "content-length", "set-cookie"}
    }
    response = Response(
        content=upstream_resp.content,
        status_code=upstream_resp.status_code,
        headers=response_headers,
        media_type=upstream_resp.headers.get("content-type"),
    )

    if path == "/api/auth/login" and request.method.upper() == "POST" and upstream_resp.status_code == 200:
        try:
            payload = json.loads(upstream_resp.content)
            token = payload.get("access_token") or payload.get("accessToken")
            if isinstance(token, str) and token:
                _set_auth_cookies(response, token)
        except Exception:
            pass
    elif path == "/api/auth/logout" and request.method.upper() == "POST":
        _clear_auth_cookies(response)
    elif (
        path == "/api/auth/me"
        and request.method.upper() == "GET"
        and upstream_resp.status_code == 200
        and cookie_token
        and not request.cookies.get(CSRF_COOKIE_NAME)
    ):
        response.set_cookie(
            key=CSRF_COOKIE_NAME,
            value=generate_csrf_token(),
            max_age=settings.auth_cookie_max_age_seconds,
            httponly=False,
            samesite="lax",
            secure=settings.cookie_secure,
            path="/",
        )

    return response
