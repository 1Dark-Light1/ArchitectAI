"""Small helpers shared by API tests."""

from __future__ import annotations

import uuid

from fastapi.testclient import TestClient

DEFAULT_PASSWORD = "password123"


def register_user(
    client: TestClient,
    email: str = "user@example.com",
    password: str = DEFAULT_PASSWORD,
) -> dict:
    response = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": password},
    )
    assert response.status_code == 201, response.text
    return response.json()


def login_user(
    client: TestClient,
    email: str = "user@example.com",
    password: str = DEFAULT_PASSWORD,
) -> dict:
    response = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password},
    )
    assert response.status_code == 200, response.text
    return response.json()


def auth_headers(token: str) -> dict[str, str]:
    # A fresh key keeps one-off test requests idempotent without making
    # separate test actions share a key. Idempotency-specific tests pass their
    # own explicit header.
    return {
        "Authorization": f"Bearer {token}",
        "Idempotency-Key": f"test-{uuid.uuid4()}",
    }


def create_project(
    client: TestClient,
    token: str,
    name: str = "Demo project",
    description: str = "An online store for clothes.",
) -> dict:
    response = client.post(
        "/api/v1/projects",
        json={"name": name, "description": description},
        headers=auth_headers(token),
    )
    assert response.status_code == 201, response.text
    return response.json()
