"""API authentication tests."""

from __future__ import annotations

from fastapi.testclient import TestClient

from backend.tests.api_helpers import auth_headers, login_user, register_user


def register(client: TestClient, email: str = "user@example.com", password: str = "password123"):
    return client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": password, "first_name": "Test"},
    )


def login(client: TestClient, email: str = "user@example.com", password: str = "password123"):
    return client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password},
    )


def test_register_returns_public_user_fields(client: TestClient) -> None:
    response = register(client)

    assert response.status_code == 201
    body = response.json()
    assert body["email"] == "user@example.com"
    assert body["roles"] == ["USER"]
    assert "password" not in body
    assert "password_hash" not in body
    assert body["is_active"] is True


def test_duplicate_email_is_conflict(client: TestClient) -> None:
    assert register(client).status_code == 201
    response = register(client)

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "email_exists"


def test_login_and_me(client: TestClient) -> None:
    register(client)
    response = login(client)

    assert response.status_code == 200
    tokens = response.json()
    assert tokens["token_type"] == "bearer"
    assert tokens["expires_in"] == 15 * 60

    me = client.get("/api/v1/auth/me", headers=auth_headers(tokens["access_token"]))
    assert me.status_code == 200
    assert me.json()["email"] == "user@example.com"
    assert me.json()["last_login_at"] is not None


def test_wrong_password_is_rejected(client: TestClient) -> None:
    register(client)
    response = login(client, password="wrong-password")

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "invalid_credentials"


def test_missing_and_invalid_tokens(client: TestClient) -> None:
    register(client)

    missing = client.get("/api/v1/auth/me")
    assert missing.status_code == 401
    assert missing.json()["error"]["code"] == "unauthorized"
    assert missing.headers["WWW-Authenticate"] == "Bearer"

    invalid = client.get(
        "/api/v1/auth/me", headers=auth_headers("not-a-real-token")
    )
    assert invalid.status_code == 401


def test_refresh_rotation_revokes_old_token(client: TestClient) -> None:
    register(client)
    tokens = login(client).json()

    refreshed = client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": tokens["refresh_token"]},
    )
    assert refreshed.status_code == 200
    new_tokens = refreshed.json()
    assert new_tokens["refresh_token"] != tokens["refresh_token"]

    reused = client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": tokens["refresh_token"]},
    )
    assert reused.status_code == 401

    ok = client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": new_tokens["refresh_token"]},
    )
    assert ok.status_code == 200


def test_logout_revokes_refresh_token(client: TestClient) -> None:
    register(client)
    tokens = login(client).json()

    logout = client.post(
        "/api/v1/auth/logout",
        json={"refresh_token": tokens["refresh_token"]},
        headers=auth_headers(tokens["access_token"]),
    )
    assert logout.status_code == 204

    refreshed = client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": tokens["refresh_token"]},
    )
    assert refreshed.status_code == 401


def test_short_password_is_validation_error(client: TestClient) -> None:
    response = client.post(
        "/api/v1/auth/register",
        json={"email": "short@example.com", "password": "123"},
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


def test_health_endpoint(client: TestClient) -> None:
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json()["database"] == "ok"
