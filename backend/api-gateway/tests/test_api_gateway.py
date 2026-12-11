from app.main import resolve_upstream, sanitize_forward_headers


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
