import hmac
import math
import secrets
import threading
import time
from urllib.parse import urlsplit

AUTH_COOKIE_NAME = "knowdesk_access_token"
CSRF_COOKIE_NAME = "knowdesk_csrf_token"
CSRF_HEADER_NAME = "x-csrf-token"
STATE_CHANGING_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


def normalize_origin(url: str | None) -> str | None:
    if not url:
        return None
    parsed = urlsplit(url.strip())
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return None
    return f"{parsed.scheme.lower()}://{parsed.netloc.lower()}"


def extract_client_ip(remote_host: str | None, forwarded_for: str | None = None, *, trust_proxy: bool = False) -> str:
    if trust_proxy and forwarded_for:
        first = forwarded_for.split(",", 1)[0].strip()
        if first:
            return first[:64]
    host = (remote_host or "").strip()
    return host[:64] if host else "unknown"


def is_origin_allowed(origin_header: str | None, referer_header: str | None, allowed_origins: list[str]) -> bool:
    allowed = {o for item in allowed_origins if (o := normalize_origin(item))}
    if origin_header:
        normalized = normalize_origin(origin_header)
        return normalized is not None and normalized in allowed
    if referer_header:
        normalized = normalize_origin(referer_header)
        return normalized is not None and normalized in allowed
    # Non-browser clients (CLI, curl, pytest) typically omit Origin and Referer.
    return True


def has_bearer_auth(authorization_header: str | None) -> bool:
    return bool(authorization_header and authorization_header.lower().startswith("bearer "))


def verify_csrf_double_submit(csrf_cookie: str | None, csrf_header: str | None) -> bool:
    if not csrf_cookie or not csrf_header:
        return False
    return hmac.compare_digest(csrf_cookie.strip(), csrf_header.strip())


def generate_csrf_token() -> str:
    return secrets.token_urlsafe(32)


def build_security_headers(*, path: str) -> dict[str, str]:
    headers = {
        "X-Content-Type-Options": "nosniff",
        "X-Frame-Options": "DENY",
        "Referrer-Policy": "strict-origin-when-cross-origin",
        "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
        "Cross-Origin-Resource-Policy": "same-site",
        "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
    }
    if path.startswith("/api/auth"):
        headers["Cache-Control"] = "no-store"
        headers["Pragma"] = "no-cache"
    return headers


class SlidingWindowRateLimiter:
    """Thread-safe in-memory per-IP sliding-window rate limiter for API Gateway."""

    def __init__(self, *, max_requests: int, window_seconds: int = 60, clock=time.monotonic) -> None:
        self.max_requests = max(1, int(max_requests))
        self.window_seconds = max(1, int(window_seconds))
        self._clock = clock
        self._lock = threading.Lock()
        self._buckets: dict[str, list[float]] = {}
        self._ops = 0

    def allow(self, key: str) -> tuple[bool, int]:
        now = self._clock()
        cutoff = now - self.window_seconds
        norm_key = (key or "unknown")[:64]

        with self._lock:
            self._ops += 1
            if self._ops % 200 == 0:
                for k in list(self._buckets.keys()):
                    kept = [t for t in self._buckets[k] if t > cutoff]
                    if kept:
                        self._buckets[k] = kept
                    else:
                        del self._buckets[k]

            timestamps = [t for t in self._buckets.get(norm_key, []) if t > cutoff]
            if len(timestamps) >= self.max_requests:
                self._buckets[norm_key] = timestamps
                retry_after = max(1, int(math.ceil((timestamps[0] + self.window_seconds) - now)))
                return False, retry_after

            timestamps.append(now)
            self._buckets[norm_key] = timestamps
            return True, 0

    def reset(self) -> None:
        with self._lock:
            self._buckets.clear()
