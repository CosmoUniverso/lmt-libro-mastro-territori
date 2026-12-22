from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from threading import Lock


@dataclass(frozen=True)
class LoginPolicy:
    max_failures: int = 5
    window: timedelta = timedelta(minutes=15)
    block_for: timedelta = timedelta(minutes=15)


class LoginGuard:
    """Small local fail-closed login throttle for the single-process pilot server.

    State is deliberately in memory: it contains no credentials and resets when the
    application restarts. A shared persistent limiter can replace this adapter later
    without changing the login route contract.
    """

    def __init__(self, policy: LoginPolicy | None = None) -> None:
        self.policy = policy or LoginPolicy()
        self._failures: dict[str, deque[datetime]] = defaultdict(deque)
        self._blocked_until: dict[str, datetime] = {}
        self._lock = Lock()

    def is_blocked(self, key: str, *, now: datetime | None = None) -> bool:
        now = now or datetime.now(timezone.utc)
        with self._lock:
            blocked_until = self._blocked_until.get(key)
            if not blocked_until:
                return False
            if blocked_until <= now:
                self._blocked_until.pop(key, None)
                self._failures.pop(key, None)
                return False
            return True

    def record_failure(self, key: str, *, now: datetime | None = None) -> None:
        now = now or datetime.now(timezone.utc)
        cutoff = now - self.policy.window
        with self._lock:
            failures = self._failures[key]
            while failures and failures[0] < cutoff:
                failures.popleft()
            failures.append(now)
            if len(failures) >= self.policy.max_failures:
                self._blocked_until[key] = now + self.policy.block_for
                failures.clear()

    def record_success(self, key: str) -> None:
        with self._lock:
            self._failures.pop(key, None)
            self._blocked_until.pop(key, None)

    def reserve(self, key: str) -> bool:
        """Atomically count even parallel attempts before running the password check."""
        now = datetime.now(timezone.utc)
        cutoff = now - self.policy.window
        with self._lock:
            failures = self._failures[key]
            while failures and failures[0] <= cutoff:
                failures.popleft()
            if len(failures) >= self.policy.max_failures:
                return False
            failures.append(now)
            return True


login_guard = LoginGuard()
