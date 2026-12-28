import math
import threading
import time
from dataclasses import dataclass


@dataclass(frozen=True)
class RateLimitDecision:
    allowed: bool
    retry_after_seconds: int = 0


class LoginRateLimiter:
    """Thread-safe in-memory sliding-window brute-force limiter for login attempts.

    Tracks failures by both (client_ip, normalized_email) and client_ip so attackers
    cannot easily brute-force a single account or spray passwords across accounts
    from the same origin.
    """

    def __init__(
        self,
        *,
        max_attempts_per_account: int = 5,
        max_attempts_per_ip: int = 20,
        window_seconds: int = 300,
        lockout_seconds: int = 900,
        clock=time.monotonic,
    ) -> None:
        self.max_attempts_per_account = max(1, int(max_attempts_per_account))
        self.max_attempts_per_ip = max(1, int(max_attempts_per_ip))
        self.window_seconds = max(1, int(window_seconds))
        self.lockout_seconds = max(1, int(lockout_seconds))
        self._clock = clock
        self._lock = threading.Lock()
        self._account_failures: dict[tuple[str, str], list[float]] = {}
        self._ip_failures: dict[str, list[float]] = {}
        self._account_locked_until: dict[tuple[str, str], float] = {}
        self._ip_locked_until: dict[str, float] = {}
        self._ops = 0

    @staticmethod
    def _normalize_ip(client_ip: str | None) -> str:
        ip = (client_ip or "").strip()
        return ip[:64] if ip else "unknown"

    @staticmethod
    def _normalize_email(email: str | None) -> str:
        return (email or "").strip().lower()[:254]

    def _prune_window(self, timestamps: list[float], now: float) -> list[float]:
        cutoff = now - self.window_seconds
        return [ts for ts in timestamps if ts > cutoff]

    def _periodic_cleanup(self, now: float) -> None:
        self._ops += 1
        if self._ops % 100 != 0:
            return
        for key in list(self._account_locked_until.keys()):
            if self._account_locked_until[key] <= now:
                del self._account_locked_until[key]
        for key in list(self._ip_locked_until.keys()):
            if self._ip_locked_until[key] <= now:
                del self._ip_locked_until[key]
        for key in list(self._account_failures.keys()):
            pruned = self._prune_window(self._account_failures[key], now)
            if pruned:
                self._account_failures[key] = pruned
            else:
                del self._account_failures[key]
        for key in list(self._ip_failures.keys()):
            pruned = self._prune_window(self._ip_failures[key], now)
            if pruned:
                self._ip_failures[key] = pruned
            else:
                del self._ip_failures[key]

    def check(self, client_ip: str | None, email: str | None) -> RateLimitDecision:
        ip = self._normalize_ip(client_ip)
        acct_key = (ip, self._normalize_email(email))
        now = self._clock()

        with self._lock:
            self._periodic_cleanup(now)
            retry_until = 0.0

            ip_lock = self._ip_locked_until.get(ip, 0.0)
            if ip_lock > now:
                retry_until = max(retry_until, ip_lock)
            elif ip in self._ip_locked_until:
                del self._ip_locked_until[ip]

            acct_lock = self._account_locked_until.get(acct_key, 0.0)
            if acct_lock > now:
                retry_until = max(retry_until, acct_lock)
            elif acct_key in self._account_locked_until:
                del self._account_locked_until[acct_key]

            if retry_until > now:
                return RateLimitDecision(
                    allowed=False,
                    retry_after_seconds=max(1, int(math.ceil(retry_until - now))),
                )
            return RateLimitDecision(allowed=True)

    def record_failure(self, client_ip: str | None, email: str | None) -> RateLimitDecision:
        ip = self._normalize_ip(client_ip)
        acct_key = (ip, self._normalize_email(email))
        now = self._clock()

        with self._lock:
            self._periodic_cleanup(now)

            acct_attempts = self._prune_window(self._account_failures.get(acct_key, []), now)
            acct_attempts.append(now)
            self._account_failures[acct_key] = acct_attempts

            ip_attempts = self._prune_window(self._ip_failures.get(ip, []), now)
            ip_attempts.append(now)
            self._ip_failures[ip] = ip_attempts

            locked_until = 0.0
            if len(acct_attempts) >= self.max_attempts_per_account:
                locked_until = max(locked_until, now + self.lockout_seconds)
                self._account_locked_until[acct_key] = locked_until
                self._account_failures.pop(acct_key, None)

            if len(ip_attempts) >= self.max_attempts_per_ip:
                locked_until = max(locked_until, now + self.lockout_seconds)
                self._ip_locked_until[ip] = locked_until
                self._ip_failures.pop(ip, None)

            if locked_until > now:
                return RateLimitDecision(
                    allowed=False,
                    retry_after_seconds=max(1, int(math.ceil(locked_until - now))),
                )
            return RateLimitDecision(allowed=True)

    def record_success(self, client_ip: str | None, email: str | None) -> None:
        ip = self._normalize_ip(client_ip)
        acct_key = (ip, self._normalize_email(email))
        with self._lock:
            self._account_failures.pop(acct_key, None)
            self._account_locked_until.pop(acct_key, None)

    def reset(self) -> None:
        with self._lock:
            self._account_failures.clear()
            self._ip_failures.clear()
            self._account_locked_until.clear()
            self._ip_locked_until.clear()
