"""Substage history and raw response API tests (B1)."""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient

from backend.app.api.dependencies import get_llm_provider
from backend.app.llm.fake_provider import FakeProvider
from backend.tests.api_helpers import (
    auth_headers,
    create_project,
    login_user,
    register_user,
)


def _token(client: TestClient, email: str = "user@example.com") -> str:
    register_user(client, email=email)
    return login_user(client, email=email)["access_token"]


def _start_run(client: TestClient, token: str, project_id: str) -> str:
    response = client.post(
        f"/api/v1/projects/{project_id}/runs",
        json={"approval_mode": "MANUAL", "description": "substage demo"},
        headers=auth_headers(token),
    )
    assert response.status_code == 202, response.text
    return response.json()["run_id"]


def _wait(client: TestClient, run_id: str) -> None:
    assert client.app.state.execution_manager.wait(
        uuid.UUID(run_id), timeout=90
    )


class FirstCallInvalidProvider(FakeProvider):
    """Makes the first analysis attempt fail schema validation once."""

    def complete(self, system_prompt, user_prompt, *, max_tokens):
        if not self.calls:
            self.calls.append("invalid")
            return "not-a-json-response"
        return super().complete(system_prompt, user_prompt, max_tokens=max_tokens)


def test_substage_history_and_detail(client: TestClient) -> None:
    token = _token(client)
    project = create_project(client, token)
    run_id = _start_run(client, token, project["id"])
    _wait(client, run_id)

    history = client.get(
        f"/api/v1/runs/{run_id}/stages/PROJECT_ANALYSIS/substages",
        headers=auth_headers(token),
    )
    assert history.status_code == 200, history.text
    body = history.json()
    assert body["stage_key"] == "PROJECT_ANALYSIS"
    assert body["include_raw"] is False
    assert len(body["items"]) == 3
    assert [item["substage_key"] for item in body["items"]] == [
        "ANALYSIS",
        "GENERATION",
        "VALIDATION",
    ]
    assert all(item["status"] == "COMPLETED" for item in body["items"])
    assert all(item["usage"]["requests"] == 1 for item in body["items"])
    assert all(item["has_raw_response"] for item in body["items"])
    assert all(item["raw_response"] is None for item in body["items"])
    assert all(item["is_current_revision"] for item in body["items"])

    with_raw = client.get(
        f"/api/v1/runs/{run_id}/stages/PROJECT_ANALYSIS/substages?include_raw=true",
        headers=auth_headers(token),
    ).json()
    assert all(item["raw_response"] for item in with_raw["items"])

    detail = client.get(
        f"/api/v1/runs/{run_id}/stages/PROJECT_ANALYSIS/substages/VALIDATION",
        headers=auth_headers(token),
    )
    assert detail.status_code == 200, detail.text
    detail_body = detail.json()
    assert detail_body["substage_key"] == "VALIDATION"
    assert detail_body["raw_response"]
    assert detail_body["validation"] is not None
    assert len(detail_body["validation"]["checks"]) == 5
    assert detail_body["usage"]["cost"]["actual_cost_status"] == "unknown"
    assert "system_prompt" not in detail_body
    assert "You are an assistant" not in detail_body["raw_response"]

    analysis = client.get(
        f"/api/v1/runs/{run_id}/stages/PROJECT_ANALYSIS/substages/ANALYSIS"
        "?revision=1&attempt=1",
        headers=auth_headers(token),
    )
    assert analysis.status_code == 200
    assert analysis.json()["attempt_number"] == 1


def test_retry_history_contains_failed_attempt(client: TestClient) -> None:
    token = _token(client)
    project = create_project(client, token)
    client.app.dependency_overrides[get_llm_provider] = (
        lambda: FirstCallInvalidProvider()
    )
    try:
        run_id = _start_run(client, token, project["id"])
        _wait(client, run_id)
    finally:
        client.app.dependency_overrides.pop(get_llm_provider, None)

    history = client.get(
        f"/api/v1/runs/{run_id}/stages/PROJECT_ANALYSIS/substages",
        headers=auth_headers(token),
    ).json()
    analysis_attempts = [
        item for item in history["items"] if item["substage_key"] == "ANALYSIS"
    ]
    assert len(analysis_attempts) == 2
    assert analysis_attempts[0]["attempt_number"] == 1
    assert analysis_attempts[0]["status"] == "FAILED"
    assert analysis_attempts[0]["error_message"]
    assert analysis_attempts[1]["attempt_number"] == 2
    assert analysis_attempts[1]["status"] == "COMPLETED"

    first = client.get(
        f"/api/v1/runs/{run_id}/stages/PROJECT_ANALYSIS/substages/ANALYSIS"
        "?revision=1&attempt=1",
        headers=auth_headers(token),
    ).json()
    assert first["raw_response"] == "not-a-json-response"
    assert first["status"] == "FAILED"


def test_substage_endpoints_hide_foreign_runs(client: TestClient) -> None:
    token_a = _token(client, "owner@example.com")
    token_b = _token(client, "intruder@example.com")
    project = create_project(client, token_a)
    run_id = _start_run(client, token_a, project["id"])
    _wait(client, run_id)

    urls = [
        f"/api/v1/runs/{run_id}/stages/PROJECT_ANALYSIS/substages",
        f"/api/v1/runs/{run_id}/stages/PROJECT_ANALYSIS/substages/ANALYSIS",
    ]
    for url in urls:
        response = client.get(url, headers=auth_headers(token_b))
        assert response.status_code == 404, response.text


def test_unknown_substage_and_attempt_are_not_found(client: TestClient) -> None:
    token = _token(client)
    project = create_project(client, token)
    run_id = _start_run(client, token, project["id"])
    _wait(client, run_id)

    unknown = client.get(
        f"/api/v1/runs/{run_id}/stages/PROJECT_ANALYSIS/substages/UNKNOWN",
        headers=auth_headers(token),
    )
    assert unknown.status_code == 404

    missing_attempt = client.get(
        f"/api/v1/runs/{run_id}/stages/PROJECT_ANALYSIS/substages/ANALYSIS"
        "?revision=9&attempt=9",
        headers=auth_headers(token),
    )
    assert missing_attempt.status_code == 404
