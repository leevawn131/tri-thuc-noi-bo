import asyncio
import httpx
from fastapi.testclient import TestClient

from app.core.security import AUTH_COOKIE_NAME, CSRF_COOKIE_NAME
from app.main import (
    api_rate_limiter,
    app,
    collect_metrics,
    login_rate_limiter,
    resolve_upstream,
    sanitize_forward_headers,
)


def test_upstream_routing():
    assert resolve_upstream("/api/auth/login")[0].endswith("8001")
    assert resolve_upstream("/api/users")[0].endswith("8001")
    assert resolve_upstream("/api/settings")[0].endswith("8001")
    assert resolve_upstream("/api/documents/upload")[0].endswith("8002")
    assert resolve_upstream("/api/qa/ask")[0].endswith("8007")
    assert resolve_upstream("/api/conversations")[0].endswith("8008")


def test_sanitize_headers_strips_spoofed_headers():
    cleaned = sanitize_forward_headers(
        {
            "Authorization": "Bearer abc",
            "X-Internal-Token": "spoof",
            "X-User-Role": "ADMIN",
            "X-Real-IP": "1.2.3.4",
            "X-Forwarded-For": "5.6.7.8",
            "Cookie": "knowdesk_access_token=secret",
            "X-CSRF-Token": "tok",
            "Content-Type": "application/json",
        },
        client_ip="10.0.0.9",
    )
    assert "Authorization" in cleaned
    assert "Content-Type" in cleaned
    assert cleaned["X-Real-IP"] == "10.0.0.9"
    assert "X-Internal-Token" not in cleaned
    assert "X-User-Role" not in cleaned
    assert "X-Forwarded-For" not in cleaned
    assert "Cookie" not in cleaned
    assert "X-CSRF-Token" not in cleaned


def test_sanitize_headers_injects_cookie_bearer_when_missing():
    cleaned = sanitize_forward_headers({"Content-Type": "application/json"}, bearer_token="cookie-jwt")
    assert cleaned["Authorization"] == "Bearer cookie-jwt"


def test_metrics_honest_partial_and_nullable_satisfaction(monkeypatch):
    monkeypatch.setattr("app.main.verify_bearer_jwt", lambda _h: {"sub": "u1"})

    class FakeClient:
        def __init__(self, **_kw):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_a):
            return False

        async def get(self, url, **_kw):
            if "8002" in url:
                return httpx.Response(200, json={"totalDocuments": 10, "indexedCount": 8, "processingCount": 1, "failedCount": 1, "needsReviewCount": 2, "conflictCount": 0, "revokedCount": 1})
            if "8001" in url:
                return httpx.Response(200, json={"activeUsersCount": 4, "totalUsers": 5, "managerCount": 1})
            raise httpx.ConnectError("conversation down")

    monkeypatch.setattr("app.main.httpx.AsyncClient", FakeClient)
    metrics = asyncio.run(collect_metrics(authorization="Bearer fake"))
    assert metrics["metricsStatus"] == "partial"
    assert metrics["totalDocuments"] == 10
    assert metrics["activeUsersCount"] == 4
    assert metrics["satisfactionRate"] is None
    assert metrics["totalAnsweredCount"] is None


def test_security_headers_present_on_gateway_responses():
    login_rate_limiter.reset()
    api_rate_limiter.reset()
    client = TestClient(app)
    resp = client.get("/health")
    assert resp.headers.get("X-Content-Type-Options") == "nosniff"
    assert resp.headers.get("X-Frame-Options") == "DENY"
    assert resp.headers.get("Referrer-Policy") == "strict-origin-when-cross-origin"
    assert "frame-ancestors 'none'" in resp.headers.get("Content-Security-Policy", "")


def test_csrf_blocks_disallowed_origin_and_missing_token():
    login_rate_limiter.reset()
    api_rate_limiter.reset()
    client = TestClient(app)

    # Disallowed Origin on state-changing request -> 403
    bad_origin = client.post(
        "/api/auth/login",
        json={"email": "a@b.vn", "password": "pw"},
        headers={"Origin": "https://evil.example.com"},
    )
    assert bad_origin.status_code == 403

    # Cookie-authenticated state-changing request without X-CSRF-Token -> 403
    client.cookies.set(AUTH_COOKIE_NAME, "fake-jwt")
    client.cookies.set(CSRF_COOKIE_NAME, "valid-csrf")
    missing_csrf = client.post(
        "/api/conversations",
        json={"title": "Test"},
        headers={"Origin": "http://localhost:5173"},
    )
    assert missing_csrf.status_code == 403

    # Mismatched X-CSRF-Token -> 403
    wrong_csrf = client.post(
        "/api/conversations",
        json={"title": "Test"},
        headers={"Origin": "http://localhost:5173", "X-CSRF-Token": "wrong-csrf"},
    )
    assert wrong_csrf.status_code == 403


def test_login_cookie_set_on_success_and_csrf_accepted_with_matching_token(monkeypatch):
    login_rate_limiter.reset()
    api_rate_limiter.reset()
    captured = {}

    class FakeClient:
        def __init__(self, **_kw):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_a):
            return False

        async def request(self, method, url, headers=None, content=None):
            captured["headers"] = headers or {}
            if url.endswith("/api/auth/login"):
                return httpx.Response(200, json={"access_token": "jwt-123", "accessToken": "jwt-123", "user": {"id": "u1"}})
            if url.endswith("/api/conversations"):
                return httpx.Response(201, json={"id": "c1", "title": "OK"})
            if url.endswith("/api/auth/logout"):
                return httpx.Response(200, json={"loggedOut": True})
            return httpx.Response(404, json={"detail": "not found"})

    monkeypatch.setattr("app.main.httpx.AsyncClient", FakeClient)
    client = TestClient(app)

    login_resp = client.post(
        "/api/auth/login",
        json={"email": "minh.anh@knowdesk.vn", "password": "pw"},
        headers={"Origin": "http://localhost:5173"},
    )
    assert login_resp.status_code == 200
    assert AUTH_COOKIE_NAME in login_resp.cookies
    assert CSRF_COOKIE_NAME in login_resp.cookies
    set_cookie_headers = login_resp.headers.get_list("set-cookie")
    auth_cookie_hdr = next(h for h in set_cookie_headers if h.startswith(f"{AUTH_COOKIE_NAME}="))
    assert "HttpOnly" in auth_cookie_hdr
    assert "samesite=lax" in auth_cookie_hdr.lower()
    assert login_resp.headers.get("Cache-Control") == "no-store"

    csrf_token = login_resp.cookies[CSRF_COOKIE_NAME]
    ok_resp = client.post(
        "/api/conversations",
        json={"title": "Hỏi đáp"},
        headers={"Origin": "http://localhost:5173", "X-CSRF-Token": csrf_token},
    )
    assert ok_resp.status_code == 201
    assert captured["headers"].get("Authorization") == "Bearer jwt-123"

    logout_resp = client.post(
        "/api/auth/logout",
        headers={"Origin": "http://localhost:5173", "X-CSRF-Token": csrf_token},
    )
    assert logout_resp.status_code == 200
    logout_cookies = " ".join(logout_resp.headers.get_list("set-cookie")).lower()
    assert "max-age=0" in logout_cookies


def test_gateway_login_rate_limit(monkeypatch):
    login_rate_limiter.reset()
    api_rate_limiter.reset()
    monkeypatch.setattr(login_rate_limiter, "max_requests", 2)

    class FakeClient:
        def __init__(self, **_kw):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_a):
            return False

        async def request(self, method, url, headers=None, content=None):
            return httpx.Response(401, json={"detail": "bad creds"})

    monkeypatch.setattr("app.main.httpx.AsyncClient", FakeClient)
    client = TestClient(app)

    assert client.post("/api/auth/login", json={"email": "a@b.vn", "password": "1"}).status_code == 401
    assert client.post("/api/auth/login", json={"email": "a@b.vn", "password": "2"}).status_code == 401
    blocked = client.post("/api/auth/login", json={"email": "a@b.vn", "password": "3"})
    assert blocked.status_code == 429
    assert blocked.headers.get("Retry-After")
