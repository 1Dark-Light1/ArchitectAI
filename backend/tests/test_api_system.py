"""System info, admin access, stage detail and error-format tests."""

from __future__ import annotations

import uuid

from fastapi.testclient import TestClient

from backend.app.db.repositories import auth as auth_repo
from backend.app.db.session import session_scope
from backend.tests.migration_helpers import head_revision
from backend.tests.api_helpers import (
    auth_headers,
    create_project,
    login_user,
    register_user,
)


def _token(client: TestClient, email: str = "user@example.com") -> str:
    register_user(client, email=email)
    return login_user(client, email=email)["access_token"]


def _start_run(client, token, project_id, approval_mode="AUTOMATIC") -> str:
    response = client.post(
        f"/api/v1/projects/{project_id}/runs",
        json={"approval_mode": approval_mode, "description": "demo run"},
        headers=auth_headers(token),
    )
    assert response.status_code == 202, response.text
    return response.json()["run_id"]


def _wait(client, run_id: str) -> None:
    assert client.app.state.execution_manager.wait(uuid.UUID(run_id), timeout=90)


def test_system_info_hides_secrets(client: TestClient) -> None:
    token = _token(client)
    response = client.get("/api/v1/system/info", headers=auth_headers(token))

    assert response.status_code == 200
    body = response.json()
    assert body["version"]
    assert body["llm_provider"] == "fake"
    assert len(body["stages"]) == 7
    assert body["database_revision"] == head_revision()
    text = response.text.lower()
    assert "api_key" not in text
    assert "jwt_secret" not in text
    assert "password" not in text


def test_system_info_requires_auth(client: TestClient) -> None:
    response = client.get("/api/v1/system/info")
    assert response.status_code == 401


def test_admin_lists_all_projects_and_user_is_forbidden(
    client: TestClient,
) -> None:
    admin_token = _token(client, "admin@example.com")
    user_token = _token(client, "member@example.com")
    create_project(client, admin_token, name="Admin project")
    create_project(client, user_token, name="Member project")

    with session_scope() as session:
        user = auth_repo.get_user_by_email(session, "admin@example.com")
        auth_repo.assign_role(session, user, "ADMIN")

    admin_view = client.get(
        "/api/v1/admin/projects", headers=auth_headers(admin_token)
    )
    assert admin_view.status_code == 200
    body = admin_view.json()
    assert body["total"] == 2
    names = {item["name"] for item in body["items"]}
    assert names == {"Admin project", "Member project"}

    forbidden = client.get(
        "/api/v1/admin/projects", headers=auth_headers(user_token)
    )
    assert forbidden.status_code == 403
    assert forbidden.json()["error"]["code"] == "forbidden"


def test_admin_soft_deleted_filter(client: TestClient) -> None:
    token = _token(client, "admin2@example.com")
    project = create_project(client, token, name="To delete")
    with session_scope() as session:
        user = auth_repo.get_user_by_email(session, "admin2@example.com")
        auth_repo.assign_role(session, user, "ADMIN")
    client.delete(
        f"/api/v1/projects/{project['id']}", headers=auth_headers(token)
    )

    default = client.get(
        "/api/v1/admin/projects", headers=auth_headers(token)
    ).json()
    assert default["total"] == 0

    with_deleted = client.get(
        "/api/v1/admin/projects?include_deleted=true",
        headers=auth_headers(token),
    ).json()
    assert with_deleted["total"] == 1
    assert with_deleted["items"][0]["deleted_at"] is not None


def test_stage_detail_contains_versions_validation_and_substages(
    client: TestClient,
) -> None:
    token = _token(client)
    project = create_project(client, token)
    run_id = _start_run(client, token, project["id"], approval_mode="MANUAL")
    _wait(client, run_id)

    response = client.get(
        f"/api/v1/runs/{run_id}/stages/PROJECT_ANALYSIS",
        headers=auth_headers(token),
    )

    assert response.status_code == 200
    body = response.json()
    assert body["version"] == 1
    assert body["versions"][0]["version"] == 1
    assert len(body["versions"]) == 1
    assert len(body["substages"]) == 3
    assert all(item["has_raw_response"] for item in body["substages"])
    assert body["validation"]["checks"]
    assert body["content"]["generated_result"]


def test_unknown_stage_is_not_found(client: TestClient) -> None:
    token = _token(client)
    project = create_project(client, token)
    run_id = _start_run(client, token, project["id"])
    _wait(client, run_id)

    response = client.get(
        f"/api/v1/runs/{run_id}/stages/NOT_A_STAGE",
        headers=auth_headers(token),
    )
    assert response.status_code == 404


def test_approve_non_pending_stage_conflicts(client: TestClient) -> None:
    token = _token(client)
    project = create_project(client, token)
    run_id = _start_run(client, token, project["id"])  # AUTOMATIC
    _wait(client, run_id)

    response = client.post(
        f"/api/v1/runs/{run_id}/stages/PROJECT_ANALYSIS/approve",
        json={"comment": "late"},
        headers=auth_headers(token),
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "invalid_state"


def test_edit_invalid_payload_is_422(client: TestClient) -> None:
    token = _token(client)
    project = create_project(client, token)
    run_id = _start_run(client, token, project["id"])
    _wait(client, run_id)

    response = client.patch(
        f"/api/v1/runs/{run_id}/stages/TECHNOLOGY_SELECTION",
        json={"payload": {"technologies": []}},
        headers=auth_headers(token),
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


def test_openapi_schema_is_available(client: TestClient) -> None:
    response = client.get("/openapi.json")
    assert response.status_code == 200
    paths = response.json()["paths"]
    expected = {
        "/api/v1/auth/register",
        "/api/v1/auth/login",
        "/api/v1/projects",
        "/api/v1/projects/{project_id}/runs",
        "/api/v1/runs/{run_id}",
        "/api/v1/runs/{run_id}/results",
        "/api/v1/runs/{run_id}/stages/{stage_key}/approve",
        "/api/v1/runs/{run_id}/stages/{stage_key}/reject",
        "/api/v1/system/info",
        "/api/v1/admin/projects",
    }
    assert expected <= set(paths)
