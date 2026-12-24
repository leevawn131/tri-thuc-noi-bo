import asyncio
import httpx

from app.main import get_metrics, resolve_upstream, sanitize_forward_headers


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
            "Content-Type": "application/json",
        }
    )
    assert "Authorization" in cleaned
    assert "Content-Type" in cleaned
    assert "X-Internal-Token" not in cleaned
    assert "X-User-Role" not in cleaned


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
    metrics = asyncio.run(get_metrics(authorization="Bearer fake"))
    assert metrics["metricsStatus"] == "partial"
    assert metrics["totalDocuments"] == 10
    assert metrics["activeUsersCount"] == 4
    assert metrics["satisfactionRate"] is None
    assert metrics["totalAnsweredCount"] is None
