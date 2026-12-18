"""Cookie-based session, CSRF and CORS tests."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from backend.app.config import get_settings
from backend.app.main import create_app
from backend.tests.api_helpers import (
    auth_headers,
    login_user,
    register_user,
)

REFRESH_COOKIE = "architectai_refresh"
CSRF_COOKIE = "architectai_csrf"
CSRF_HEADER = "X-CSRF-Token"


def _login(client: TestClient, email: str = "cookie@example.com") -> dict:
    register_user(client, email=email)
    response = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "password123"},
    )
    assert response.status_code == 200, response.text
    return response.json()


def _set_cookie_headers(response) -> dict[str, str]:
    headers: dict[str, str] = {}
    for header in response.headers.get_list("set-cookie"):
        name = header.split("=", 1)[0]
        headers[name] = header
    return headers


def test_login_sets_httponly_refresh_and_readable_csrf_cookie(
    client: TestClient,
) -> None:
    tokens = _login(client)
    assert tokens["refresh_token"]

    cookies = _set_cookie_headers(
        client.post(
            "/api/v1/auth/login",
            json={"email": "cookie@example.com", "password": "password123"},
        )
    )
    refresh = cookies[REFRESH_COOKIE]
    csrf = cookies[CSRF_COOKIE]

    assert "httponly" in refresh.lower()
    assert "path=/api/v1/auth" in refresh.lower()
    assert "samesite=lax" in refresh.lower()
    assert "secure" not in refresh.lower()  # test environment is http

    assert "httponly" not in csrf.lower()
    assert "path=/" in csrf.lower()
    assert "samesite=lax" in csrf.lower()

    assert client.cookies.get(REFRESH_COOKIE)
    assert client.cookies.get(CSRF_COOKIE)


def test_refresh_requires_valid_signed_csrf_token(client: TestClient) -> None:
    _login(client)

    missing = client.post("/api/v1/auth/refresh")
    assert missing.status_code == 403
    assert missing.json()["error"]["code"] == "csrf_failed"

    wrong = client.post(
        "/api/v1/auth/refresh", headers={CSRF_HEADER: "wrong"}
    )
    assert wrong.status_code == 403

    csrf = client.cookies.get(CSRF_COOKIE)
    refresh = client.cookies.get(REFRESH_COOKIE)
    forged = client.post(
        "/api/v1/auth/refresh",
        headers={
            "Cookie": f"{REFRESH_COOKIE}={refresh}; {CSRF_COOKIE}=forged.value",
            CSRF_HEADER: "forged.value",
        },
    )
    assert forged.status_code == 403

    ok = client.post("/api/v1/auth/refresh", headers={CSRF_HEADER: csrf})
    assert ok.status_code == 200, ok.text
    assert ok.json()["access_token"]
    assert ok.json()["refresh_token"] is None or ok.json()["refresh_token"]


def test_refresh_rotates_and_revokes_old_cookie(client: TestClient) -> None:
    _login(client)
    old_refresh = client.cookies.get(REFRESH_COOKIE)
    csrf = client.cookies.get(CSRF_COOKIE)

    refreshed = client.post(
        "/api/v1/auth/refresh", headers={CSRF_HEADER: csrf}
    )
    assert refreshed.status_code == 200
    new_refresh = client.cookies.get(REFRESH_COOKIE)
    assert new_refresh and new_refresh != old_refresh

    client.cookies.clear()
    replay = client.post(
        "/api/v1/auth/refresh",
        headers={
            "Cookie": f"{REFRESH_COOKIE}={old_refresh}; {CSRF_COOKIE}={csrf}",
            CSRF_HEADER: csrf,
        },
    )
    assert replay.status_code == 401
    assert replay.json()["error"]["code"] == "invalid_refresh_token"


def test_logout_revokes_session_and_clears_cookies(client: TestClient) -> None:
    _login(client)
    refresh = client.cookies.get(REFRESH_COOKIE)
    csrf = client.cookies.get(CSRF_COOKIE)

    response = client.post(
        "/api/v1/auth/logout", headers={CSRF_HEADER: csrf}
    )
    assert response.status_code == 204
    cleared = _set_cookie_headers(response)
    assert "max-age=0" in cleared[REFRESH_COOKIE].lower()
    assert "max-age=0" in cleared[CSRF_COOKIE].lower()
    assert client.cookies.get(REFRESH_COOKIE) is None

    client.cookies.clear()
    replay = client.post(
        "/api/v1/auth/refresh",
        headers={
            "Cookie": f"{REFRESH_COOKIE}={refresh}; {CSRF_COOKIE}={csrf}",
            CSRF_HEADER: csrf,
        },
    )
    assert replay.status_code == 401


def test_origin_is_checked_for_cookie_requests(client: TestClient) -> None:
    _login(client)
    csrf = client.cookies.get(CSRF_COOKIE)

    response = client.post(
        "/api/v1/auth/refresh",
        headers={CSRF_HEADER: csrf, "Origin": "https://evil.example"},
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "csrf_failed"


def test_cors_preflight_allows_csrf_header(client: TestClient) -> None:
    response = client.options(
        "/api/v1/auth/refresh",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "x-csrf-token",
        },
    )
    assert response.status_code == 200
    assert (
        response.headers["access-control-allow-origin"]
        == "http://localhost:5173"
    )
    assert response.headers["access-control-allow-credentials"] == "true"
    assert "x-csrf-token" in response.headers[
        "access-control-allow-headers"
    ].lower()


def test_production_cookie_configuration(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ENV", "production")
    monkeypatch.setenv("AUTH_COOKIE_SECURE", "true")
    monkeypatch.setenv("JWT_SECRET", "production-test-secret-at-least-32-bytes-long")
    get_settings.cache_clear()
    try:
        app = create_app()
        with TestClient(app) as production_client:
            register_user(production_client, email="prod@example.com")
            response = production_client.post(
                "/api/v1/auth/login",
                json={"email": "prod@example.com", "password": "password123"},
            )
            assert response.status_code == 200
            body = response.json()
            assert body["refresh_token"] is None
            cookies = _set_cookie_headers(response)
            assert "secure" in cookies[REFRESH_COOKIE].lower()
            assert "httponly" in cookies[REFRESH_COOKIE].lower()

            # Body refresh tokens are rejected in production.
            legacy = production_client.post(
                "/api/v1/auth/refresh",
                json={"refresh_token": "legacy-token"},
            )
            assert legacy.status_code == 400
            assert legacy.json()["error"]["code"] == "legacy_refresh_disabled"

            # Origin is mandatory for cookie-based refresh in production.
            no_origin = production_client.post(
                "/api/v1/auth/refresh",
                headers={
                    "Cookie": f"{REFRESH_COOKIE}=whatever; {CSRF_COOKIE}=whatever",
                    CSRF_HEADER: "whatever",
                },
            )
            assert no_origin.status_code == 403
    finally:
        get_settings.cache_clear()


def test_samesite_none_requires_secure_cookie(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AUTH_COOKIE_SAMESITE", "none")
    monkeypatch.setenv("AUTH_COOKIE_SECURE", "false")
    get_settings.cache_clear()
    try:
        with pytest.raises(ValueError):
            _ = get_settings().cookie_samesite
    finally:
        get_settings.cache_clear()


def test_cookie_domain_can_be_shared_with_subdomains(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CSRF_COOKIE_DOMAIN", ".example.com")
    monkeypatch.setenv("AUTH_COOKIE_DOMAIN", ".example.com")
    get_settings.cache_clear()
    try:
        register_user(client, email="subdomain@example.com")
        response = client.post(
            "/api/v1/auth/login",
            json={"email": "subdomain@example.com", "password": "password123"},
        )
        assert response.status_code == 200
        cookies = _set_cookie_headers(response)
        assert "domain=.example.com" in cookies[CSRF_COOKIE].lower()
        assert "domain=.example.com" in cookies[REFRESH_COOKIE].lower()
    finally:
        get_settings.cache_clear()


def test_access_token_still_works_with_cookie_sessions(client: TestClient) -> None:
    tokens = _login(client)
    me = client.get(
        "/api/v1/auth/me", headers=auth_headers(tokens["access_token"])
    )
    assert me.status_code == 200
    assert me.json()["email"] == "cookie@example.com"
