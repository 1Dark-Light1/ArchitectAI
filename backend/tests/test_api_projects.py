"""Project CRUD API tests, including ownership isolation."""

from __future__ import annotations

import uuid

from fastapi.testclient import TestClient
from sqlalchemy import event

from backend.app.db.session import get_engine
from backend.app.services.run_service import create_run
from backend.tests.api_helpers import (
    auth_headers,
    create_project,
    login_user,
    register_user,
)


def _token(client: TestClient, email: str = "user@example.com") -> str:
    register_user(client, email=email)
    return login_user(client, email=email)["access_token"]


def test_create_project_returns_description_version(client: TestClient) -> None:
    token = _token(client)
    project = create_project(client, token)

    assert project["name"] == "Demo project"
    assert project["status"] == "ACTIVE"
    assert project["description_version"] == 1
    assert project["description"] == "An online store for clothes."
    assert project["deleted_at"] is None


def test_list_projects_only_returns_owner_items(client: TestClient) -> None:
    token_a = _token(client, "a@example.com")
    token_b = _token(client, "b@example.com")
    create_project(client, token_a, name="A project")
    create_project(client, token_b, name="B project")

    response = client.get("/api/v1/projects", headers=auth_headers(token_a))

    assert response.status_code == 200
    names = [item["name"] for item in response.json()]
    assert names == ["A project"]


def test_get_update_delete_project(client: TestClient) -> None:
    token = _token(client)
    project = create_project(client, token)

    fetched = client.get(
        f"/api/v1/projects/{project['id']}", headers=auth_headers(token)
    )
    assert fetched.status_code == 200

    updated = client.patch(
        f"/api/v1/projects/{project['id']}",
        json={"name": "Renamed", "status": "ARCHIVED", "description": "New text"},
        headers=auth_headers(token),
    )
    assert updated.status_code == 200
    body = updated.json()
    assert body["name"] == "Renamed"
    assert body["status"] == "ARCHIVED"
    assert body["description_version"] == 2

    deleted = client.delete(
        f"/api/v1/projects/{project['id']}", headers=auth_headers(token)
    )
    assert deleted.status_code == 204

    gone = client.get(
        f"/api/v1/projects/{project['id']}", headers=auth_headers(token)
    )
    assert gone.status_code == 404

    listed = client.get("/api/v1/projects", headers=auth_headers(token))
    assert listed.json() == []


def test_delete_project_with_active_run_conflicts(client: TestClient) -> None:
    token = _token(client)
    project = create_project(client, token)

    me = client.get("/api/v1/auth/me", headers=auth_headers(token)).json()
    create_run(project_id=project["id"], user_id=me["id"])

    response = client.delete(
        f"/api/v1/projects/{project['id']}", headers=auth_headers(token)
    )

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "active_run_exists"


def test_foreign_project_is_not_found(client: TestClient) -> None:
    token_a = _token(client, "owner@example.com")
    token_b = _token(client, "intruder@example.com")
    project = create_project(client, token_a)

    for method, payload in (("get", None), ("patch", {"name": "x"}), ("delete", None)):
        response = getattr(client, method)(
            f"/api/v1/projects/{project['id']}",
            headers=auth_headers(token_b),
            **({"json": payload} if payload else {}),
        )
        assert response.status_code == 404, response.text
        assert response.json()["error"]["code"] == "not_found"


def test_project_validation_errors(client: TestClient) -> None:
    token = _token(client)

    response = client.post(
        "/api/v1/projects",
        json={"name": "", "description": ""},
        headers=auth_headers(token),
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


def test_project_pagination(client: TestClient) -> None:
    token = _token(client)
    for index in range(3):
        create_project(client, token, name=f"Project {index}")

    first = client.get(
        "/api/v1/projects?limit=2", headers=auth_headers(token)
    ).json()
    second = client.get(
        "/api/v1/projects?limit=2&offset=2", headers=auth_headers(token)
    ).json()

    assert len(first) == 2
    assert len(second) == 1


def test_project_without_runs_has_zero_progress(client: TestClient) -> None:
    token = _token(client)
    project = create_project(client, token)

    body = client.get(
        f"/api/v1/projects/{project['id']}", headers=auth_headers(token)
    ).json()

    assert body["runs_count"] == 0
    assert body["latest_run"] is None


def test_project_progress_reflects_real_run_state(client: TestClient) -> None:
    token = _token(client)
    project = create_project(client, token)

    started = client.post(
        f"/api/v1/projects/{project['id']}/runs",
        json={"description": "progress demo"},
        headers=auth_headers(token),
    )
    assert started.status_code == 202
    run_id = started.json()["run_id"]
    assert client.app.state.execution_manager.wait(
        uuid.UUID(run_id), timeout=90
    )

    body = client.get(
        f"/api/v1/projects/{project['id']}", headers=auth_headers(token)
    ).json()
    assert body["runs_count"] == 1
    latest = body["latest_run"]
    assert latest["status"] == "COMPLETED"
    assert latest["completed_stages"] == 7
    assert latest["total_stages"] == 7
    assert latest["progress_percent"] == 100.0
    assert latest["current_stage"] is None

    me = client.get("/api/v1/auth/me", headers=auth_headers(token)).json()
    create_run(project_id=project["id"], user_id=me["id"])

    body = client.get(
        f"/api/v1/projects/{project['id']}", headers=auth_headers(token)
    ).json()
    assert body["runs_count"] == 2
    latest = body["latest_run"]
    assert latest["status"] == "PENDING"
    assert latest["completed_stages"] == 0
    assert latest["progress_percent"] == 0.0
    assert latest["current_stage"] == "PROJECT_ANALYSIS"

    listed = client.get("/api/v1/projects", headers=auth_headers(token)).json()
    assert listed[0]["runs_count"] == 2
    assert listed[0]["latest_run"]["current_stage"] == "PROJECT_ANALYSIS"


def test_project_list_queries_are_batched(client: TestClient) -> None:
    token = _token(client)
    for index in range(5):
        create_project(client, token, name=f"Batch project {index}")

    counter = {"count": 0}
    engine = get_engine()

    def _listener(*_args) -> None:
        counter["count"] += 1

    event.listen(engine, "before_cursor_execute", _listener)
    try:
        response = client.get(
            "/api/v1/projects", headers=auth_headers(token)
        )
    finally:
        event.remove(engine, "before_cursor_execute", _listener)

    assert response.status_code == 200
    assert len(response.json()) == 5
    # auth + projects + latest descriptions + latest runs + run counts
    # + completed counts + current stages. Five projects must not mean 5x queries.
    assert counter["count"] <= 10, counter["count"]
