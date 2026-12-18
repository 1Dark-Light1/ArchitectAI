"""Statistics API tests (B2)."""

from __future__ import annotations

import uuid

from fastapi.testclient import TestClient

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


def _start_and_wait(client: TestClient, token: str, project_id: str) -> str:
    response = client.post(
        f"/api/v1/projects/{project_id}/runs",
        json={"description": "statistics demo"},
        headers=auth_headers(token),
    )
    assert response.status_code == 202, response.text
    run_id = response.json()["run_id"]
    assert client.app.state.execution_manager.wait(
        uuid.UUID(run_id), timeout=90
    )
    return run_id


def _setup(client: TestClient) -> tuple[str, str, str]:
    token = _token(client)
    project = create_project(client, token)
    _start_and_wait(client, token, project["id"])
    second = create_project(client, token, name="Pending project")
    me = client.get("/api/v1/auth/me", headers=auth_headers(token)).json()
    create_run(project_id=second["id"], user_id=me["id"])
    return token, project["id"], second["id"]


def test_overview_aggregates_and_cost_semantics(client: TestClient) -> None:
    token, _project_id, _second_id = _setup(client)

    response = client.get(
        "/api/v1/statistics/overview?range=30d",
        headers=auth_headers(token),
    )
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["projects_total"] == 2
    assert body["runs"]["total"] == 2
    assert body["runs"]["completed"] == 1
    assert body["runs"]["active"] == 1
    assert body["runs"]["failed"] == 0
    assert body["runs"]["success_rate"] == 100.0
    assert body["average_duration_seconds"] is not None

    usage = body["usage"]
    assert usage["requests"] == 21
    assert usage["fake_requests"] == 21
    assert body["providers"] == {"fake": 21}
    assert usage["token"]["input_tokens"] is None
    assert usage["token"]["status"] == "unknown"
    assert usage["token"]["estimated_input_tokens"] > 0
    assert usage["cost"]["actual_cost_usd"] is None
    assert usage["cost"]["actual_cost_status"] == "unknown"
    assert usage["cost"]["estimated_cost_status"] == "unknown"
    assert usage["cost"]["requests_without_cost"] == 21

    assert len(body["active_runs"]) == 1
    assert body["active_runs"][0]["status"] == "PENDING"
    assert body["active_runs"][0]["current_stage"] == "PROJECT_ANALYSIS"
    assert len(body["recent_runs"]) == 2
    assert body["recent_events"]


def test_timeseries_zero_fills_and_sums_usage(client: TestClient) -> None:
    token, _project_id, _second_id = _setup(client)

    response = client.get(
        "/api/v1/statistics/timeseries?range=30d",
        headers=auth_headers(token),
    )
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["bucket"] == "day"
    points = body["points"]
    assert len(points) == 31
    assert sum(point["runs_total"] for point in points) == 2
    assert sum(point["runs_completed"] for point in points) == 1
    assert sum(point["requests"] for point in points) == 21
    assert sum(point["estimated_input_tokens"] for point in points) > 0
    assert all(point["estimated_cost_usd"] is None for point in points)


def test_stage_and_model_statistics(client: TestClient) -> None:
    token, _project_id, _second_id = _setup(client)

    stages = client.get(
        "/api/v1/statistics/stages?range=30d",
        headers=auth_headers(token),
    ).json()["stages"]
    assert len(stages) == 7
    analysis = next(item for item in stages if item["stage_key"] == "PROJECT_ANALYSIS")
    assert analysis["executions"] == 2  # completed run plus the pending one
    assert analysis["completed"] == 1
    assert analysis["average_duration_seconds"] is not None

    models = client.get(
        "/api/v1/statistics/models?range=30d",
        headers=auth_headers(token),
    ).json()["models"]
    assert len(models) == 1
    model = models[0]
    assert model["provider"] == "fake"
    assert model["fake_provider"] is True
    assert model["requests"] == 21
    assert model["input_tokens"] is None
    assert model["estimated_input_tokens"] > 0
    assert model["estimated_cost_usd"] is None
    assert model["estimated_cost_status"] == "unknown"


def test_project_filter_and_ownership(client: TestClient) -> None:
    token, project_id, second_id = _setup(client)

    filtered = client.get(
        f"/api/v1/statistics/overview?range=30d&project_id={second_id}",
        headers=auth_headers(token),
    ).json()
    assert filtered["runs"]["total"] == 1
    assert filtered["runs"]["active"] == 1
    assert filtered["usage"]["requests"] == 0
    assert filtered["active_runs"][0]["project_id"] == second_id

    other = _token(client, "other@example.com")
    empty = client.get(
        "/api/v1/statistics/overview?range=30d",
        headers=auth_headers(other),
    ).json()
    assert empty["projects_total"] == 0
    assert empty["runs"]["total"] == 0
    assert empty["usage"]["requests"] == 0

    forbidden = client.get(
        f"/api/v1/statistics/overview?range=30d&project_id={project_id}",
        headers=auth_headers(other),
    )
    assert forbidden.status_code == 404


def test_invalid_range_is_validation_error(client: TestClient) -> None:
    token = _token(client)
    response = client.get(
        "/api/v1/statistics/overview?range=year",
        headers=auth_headers(token),
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"
