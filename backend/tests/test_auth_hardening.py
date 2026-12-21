"""Login throttle and refresh-token reuse detection."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from sqlalchemy import update

from backend.app.config import get_settings
from backend.app.db.models import UserSession
from backend.app.db.session import session_scope
from backend.tests.api_helpers import DEFAULT_PASSWORD, register_user

ORIGIN = "http://localhost:5173"


def _login(client: TestClient, email: str, password: str = DEFAULT_PASSWORD):
    return client.post(
        "/api/v1/auth/login", json={"email": email, "password": password}
    )


def _refresh(client: TestClient, token: str | None = None):
    if token is not None:
        csrf = client.cookies.get("architectai_csrf", "")
        client.cookies.clear()
        client.cookies.set("architectai_refresh", token, path="/api/v1/auth")
        client.cookies.set("architectai_csrf", csrf, path="/")
    return client.post(
        "/api/v1/auth/refresh",
        headers={
            "Origin": ORIGIN,
            "X-CSRF-Token": client.cookies.get("architectai_csrf", ""),
        },
    )


def test_login_is_blocked_after_too_many_failures_and_recovers(client, monkeypatch):
    monkeypatch.setenv("LOGIN_MAX_FAILURES", "3")
    get_settings.cache_clear()
    register_user(client, "throttle@example.com")
    for _ in range(3):
        assert _login(client, "throttle@example.com", "wrong-password").status_code == 401
    blocked = _login(client, "throttle@example.com")  # even the right password
    assert blocked.status_code == 429
    assert blocked.json()["error"]["code"] == "too_many_attempts"
    assert blocked.json()["error"]["details"]["retry_after_seconds"] > 0
    # another account is not affected
    register_user(client, "other@example.com")
    assert _login(client, "other@example.com").status_code == 200
    from backend.app.core import login_throttle

    login_throttle.reset("throttle@example.com")
    assert _login(client, "throttle@example.com").status_code == 200
    get_settings.cache_clear()


def test_unknown_user_is_throttled_like_a_known_one(client, monkeypatch):
    monkeypatch.setenv("LOGIN_MAX_FAILURES", "2")
    get_settings.cache_clear()
    for _ in range(2):
        assert _login(client, "ghost@example.com", "x" * 12).status_code == 401
    assert _login(client, "ghost@example.com", "x" * 12).status_code == 429
    get_settings.cache_clear()


def test_successful_login_clears_failure_count(client, monkeypatch):
    monkeypatch.setenv("LOGIN_MAX_FAILURES", "3")
    get_settings.cache_clear()
    register_user(client, "reset@example.com")
    for _ in range(2):
        _login(client, "reset@example.com", "wrong-password")
    assert _login(client, "reset@example.com").status_code == 200
    for _ in range(2):
        assert _login(client, "reset@example.com", "wrong-password").status_code == 401
    get_settings.cache_clear()


def _age_revocations(seconds: int) -> None:
    with session_scope() as db:
        db.execute(
            update(UserSession)
            .where(UserSession.revoked_at.is_not(None))
            .values(
                revoked_at=datetime.now(timezone.utc) - timedelta(seconds=seconds),
                created_at=datetime.now(timezone.utc) - timedelta(seconds=seconds + 5),
            )
        )


def test_replaying_a_rotated_refresh_token_revokes_every_session(client):
    register_user(client, "reuse@example.com")
    assert _login(client, "reuse@example.com").status_code == 200
    old_cookie = client.cookies.get("architectai_refresh")
    assert _refresh(client).status_code == 200  # rotation: old token revoked
    new_cookie = client.cookies.get("architectai_refresh")
    assert new_cookie != old_cookie
    _age_revocations(60)  # outside the concurrent-tab grace period

    assert _refresh(client, old_cookie).status_code == 401  # replay
    assert _refresh(client, new_cookie).status_code == 401  # legitimate token is gone too


def test_immediate_replay_within_grace_keeps_the_new_session(client):
    register_user(client, "grace@example.com")
    _login(client, "grace@example.com")
    old_cookie = client.cookies.get("architectai_refresh")
    assert _refresh(client).status_code == 200
    new_cookie = client.cookies.get("architectai_refresh")

    assert _refresh(client, old_cookie).status_code == 401  # a tab loses the race
    assert _refresh(client, new_cookie).status_code == 200  # but the user stays signed in
