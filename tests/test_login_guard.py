from datetime import datetime, timedelta, timezone

from app.login_guard import LoginGuard, LoginPolicy


def test_login_guard_blocks_and_expires():
    policy = LoginPolicy(max_failures=3, window=timedelta(minutes=10), block_for=timedelta(minutes=5))
    guard = LoginGuard(policy)
    now = datetime(2026, 7, 25, 12, 0, tzinfo=timezone.utc)

    for offset in range(3):
        guard.record_failure("client:user", now=now + timedelta(seconds=offset))

    assert guard.is_blocked("client:user", now=now + timedelta(minutes=1))
    assert not guard.is_blocked("client:user", now=now + timedelta(minutes=6))


def test_login_guard_success_clears_failures():
    guard = LoginGuard(LoginPolicy(max_failures=2))
    guard.record_failure("client:user")
    guard.record_success("client:user")
    guard.record_failure("client:user")
    assert not guard.is_blocked("client:user")
