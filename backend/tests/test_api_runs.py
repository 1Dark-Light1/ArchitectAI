"""Workflow run API tests: background execution, polling, conflicts, ownership."""

from __future__ import annotations

import time
import uuid
from datetime import datetime, timezone

from fastapi.testclient import TestClient
from sqlalchemy import select

from backend.app.api.dependencies import get_llm_provider
from backend.app.db.models import WorkflowRun, WorkflowStageExecution
from backend.app.db.repositories import operations as operations_repo
from backend.app.db.repositories import projects as projects_repo
from backend.app.db.session import session_scope
from backend.app.llm.fake_provider import FakeProvider
from backend.app.services.execution_manager import recover_and_queue
from backend.app.services.run_service import create_run
from backend.tests.api_helpers import (
    auth_headers,
    create_project,
    login_user,
    register_user,
)
from backend.tests.payloads import technology_selection_payload

DESCRIPTION = "Online store for clothes with a cart."


def _token(client: TestClient, email: str = "user@example.com") -> str:
    register_user(client, email=email)
    return login_user(client, email=email)["access_token"]


def _user_id(client: TestClient, token: str) -> str:
    return client.get("/api/v1/auth/me", headers=auth_headers(token)).json()["id"]


def _start_run(
    client: TestClient,
    token: str,
    project_id: str,
    approval_mode: str = "AUTOMATIC",
) -> str:
    response = client.post(
        f"/api/v1/projects/{project_id}/runs",
        json={"approval_mode": approval_mode, "description": DESCRIPTION},
        headers=auth_headers(token),
    )
    assert response.status_code == 202, response.text
    return response.json()["run_id"]


def _wait(client: TestClient, run_id: str, timeout: float = 90.0) -> None:
    assert client.app.state.execution_manager.wait(
        uuid.UUID(run_id), timeout=timeout
    ), "background run did not finish in time"


def _run(client: TestClient, token: str, run_id: str) -> dict:
    response = client.get(f"/api/v1/runs/{run_id}", headers=auth_headers(token))
    assert response.status_code == 200, response.text
    return response.json()


def _mark_stage_failed(run_id: str, stage_key: str) -> None:
    with session_scope() as session:
        run = session.get(WorkflowRun, uuid.UUID(run_id))
        stage = session.scalar(
            select(WorkflowStageExecution).where(
                WorkflowStageExecution.workflow_run_id == uuid.UUID(run_id),
                WorkflowStageExecution.stage_key == stage_key,
            )
        )
        assert run is not None and stage is not None
        stage.status = "FAILED"
        stage.approval_status = "NOT_REQUIRED"
        stage.completed_at = datetime.now(timezone.utc)
        run.status = "FAILED"
        run.pause_reason = None
        run.completed_at = datetime.now(timezone.utc)


def test_automatic_run_runs_in_background_and_completes(client: TestClient) -> None:
    token = _token(client)
    project = create_project(client, token)

    run_id = _start_run(client, token, project["id"])
    _wait(client, run_id)

    detail = _run(client, token, run_id)
    assert detail["status"] == "COMPLETED"
    assert len(detail["stages"]) == 7
    assert all(stage["status"] == "COMPLETED" for stage in detail["stages"])
    assert detail["usage"]["requests"] == 21
    assert detail["pause_reason"] is None

    results = client.get(
        f"/api/v1/runs/{run_id}/results", headers=auth_headers(token)
    )
    assert results.status_code == 200
    body = results.json()
    assert len(body["stages"]) == 7
    first = body["stages"][0]
    assert first["version"] == 1
    assert "generated_result" in first["content"]
    assert first["validation"]["checks"]

    events = client.get(
        f"/api/v1/runs/{run_id}/events", headers=auth_headers(token)
    ).json()
    types = {item["event_type"] for item in events["items"]}
    assert {"RUN_CREATED", "RUN_STARTED", "RUN_COMPLETED"} <= types
    assert events["total"] >= 17


def test_list_project_runs(client: TestClient) -> None:
    token = _token(client)
    project = create_project(client, token)
    run_id = _start_run(client, token, project["id"])
    _wait(client, run_id)

    response = client.get(
        f"/api/v1/projects/{project['id']}/runs", headers=auth_headers(token)
    )

    assert response.status_code == 200
    items = response.json()
    assert len(items) == 1
    assert items[0]["id"] == run_id
    assert items[0]["completed_stages"] == 7


def test_manual_approval_flow_via_api(client: TestClient) -> None:
    token = _token(client)
    project = create_project(client, token)

    run_id = _start_run(client, token, project["id"], approval_mode="MANUAL")
    _wait(client, run_id)

    detail = _run(client, token, run_id)
    assert detail["status"] == "NEEDS_REVIEW"
    assert detail["pause_reason"] == "approval_required"
    assert detail["stages"][0]["approval_status"] == "PENDING"

    approved = client.post(
        f"/api/v1/runs/{run_id}/stages/PROJECT_ANALYSIS/approve",
        json={"comment": "looks good"},
        headers=auth_headers(token),
    )
    assert approved.status_code == 200

    resumed = client.post(
        f"/api/v1/runs/{run_id}/resume", headers=auth_headers(token)
    )
    assert resumed.status_code == 202
    _wait(client, run_id)

    detail = _run(client, token, run_id)
    assert detail["status"] == "NEEDS_REVIEW"
    assert detail["stages"][0]["approval_status"] == "APPROVED"
    assert detail["stages"][1]["approval_status"] == "PENDING"

    rejected_without_comment = client.post(
        f"/api/v1/runs/{run_id}/stages/TECHNOLOGY_SELECTION/reject",
        json={},
        headers=auth_headers(token),
    )
    assert rejected_without_comment.status_code == 422

    rejected = client.post(
        f"/api/v1/runs/{run_id}/stages/TECHNOLOGY_SELECTION/reject",
        json={"comment": "wrong stack"},
        headers=auth_headers(token),
    )
    assert rejected.status_code == 200

    resumed = client.post(
        f"/api/v1/runs/{run_id}/resume", headers=auth_headers(token)
    )
    assert resumed.status_code == 202
    _wait(client, run_id)

    detail = _run(client, token, run_id)
    assert detail["status"] == "PAUSED"
    assert detail["stages"][2]["status"] == "PENDING"


def test_edit_result_revalidates_and_invalidates_downstream(
    client: TestClient,
) -> None:
    token = _token(client)
    project = create_project(client, token)
    run_id = _start_run(client, token, project["id"])
    _wait(client, run_id)

    response = client.patch(
        f"/api/v1/runs/{run_id}/stages/TECHNOLOGY_SELECTION",
        json={
            "payload": technology_selection_payload("Vue"),
            "comment": "use Vue",
        },
        headers=auth_headers(token),
    )
    assert response.status_code == 202, response.text
    _wait(client, run_id)

    detail = _run(client, token, run_id)
    assert detail["status"] == "PAUSED"
    assert detail["pause_reason"] == "result_edited"
    assert detail["stages"][1]["version"] == 2
    assert all(
        stage["status"] == "INVALIDATED" for stage in detail["stages"][2:]
    )

    resumed = client.post(
        f"/api/v1/runs/{run_id}/resume", headers=auth_headers(token)
    )
    assert resumed.status_code == 202
    _wait(client, run_id)

    detail = _run(client, token, run_id)
    assert detail["status"] == "COMPLETED"
    assert all(
        stage["status"] == "COMPLETED" for stage in detail["stages"][2:]
    )


def test_regenerate_rejected_stage(client: TestClient) -> None:
    token = _token(client)
    project = create_project(client, token)
    run_id = _start_run(client, token, project["id"], approval_mode="MANUAL")
    _wait(client, run_id)
    client.post(
        f"/api/v1/runs/{run_id}/stages/PROJECT_ANALYSIS/approve",
        json={"comment": "ok"},
        headers=auth_headers(token),
    )
    client.post(f"/api/v1/runs/{run_id}/resume", headers=auth_headers(token))
    _wait(client, run_id)
    client.post(
        f"/api/v1/runs/{run_id}/stages/TECHNOLOGY_SELECTION/reject",
        json={"comment": "redo"},
        headers=auth_headers(token),
    )

    response = client.post(
        f"/api/v1/runs/{run_id}/stages/TECHNOLOGY_SELECTION/regenerate",
        headers=auth_headers(token),
    )
    assert response.status_code == 202
    _wait(client, run_id)

    detail = _run(client, token, run_id)
    assert detail["status"] == "NEEDS_REVIEW"
    stage = detail["stages"][1]
    assert stage["status"] == "COMPLETED"
    assert stage["execution_revision"] == 2
    assert stage["approval_status"] == "PENDING"


def test_regenerate_failed_stage_in_background(client: TestClient) -> None:
    token = _token(client)
    project = create_project(client, token)
    run_id = _start_run(client, token, project["id"], approval_mode="AUTOMATIC")
    _wait(client, run_id)
    _mark_stage_failed(run_id, "TECHNOLOGY_SELECTION")

    response = client.post(
        f"/api/v1/runs/{run_id}/stages/TECHNOLOGY_SELECTION/regenerate",
        headers=auth_headers(token),
    )
    assert response.status_code == 202
    _wait(client, run_id)

    detail = _run(client, token, run_id)
    assert detail["status"] == "COMPLETED"
    stage = detail["stages"][1]
    assert stage["status"] == "COMPLETED"
    assert stage["execution_revision"] == 2
    assert stage["approval_status"] == "NOT_REQUIRED"
    for downstream in detail["stages"][2:]:
        assert downstream["status"] == "COMPLETED"
        assert downstream["execution_revision"] == 2

    resume = client.post(
        f"/api/v1/runs/{run_id}/resume", headers=auth_headers(token)
    )
    assert resume.status_code == 409
    assert resume.json()["error"]["code"] == "invalid_state"


def test_cancel_and_conflicts(client: TestClient) -> None:
    token = _token(client)
    project = create_project(client, token)
    run_id = _start_run(client, token, project["id"], approval_mode="MANUAL")
    _wait(client, run_id)

    cancelled = client.post(
        f"/api/v1/runs/{run_id}/cancel", headers=auth_headers(token)
    )
    assert cancelled.status_code == 200

    resume = client.post(
        f"/api/v1/runs/{run_id}/resume", headers=auth_headers(token)
    )
    assert resume.status_code == 409
    assert resume.json()["error"]["code"] == "invalid_state"

    pending_project = create_project(client, token, name="Pending project")
    me = client.get("/api/v1/auth/me", headers=auth_headers(token)).json()
    create_run(project_id=pending_project["id"], user_id=me["id"])

    conflict = client.post(
        f"/api/v1/projects/{pending_project['id']}/runs",
        json={"description": "another"},
        headers=auth_headers(token),
    )
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "active_run_exists"


def test_foreign_run_access_is_hidden(client: TestClient) -> None:
    token_a = _token(client, "owner@example.com")
    token_b = _token(client, "intruder@example.com")
    project = create_project(client, token_a)
    run_id = _start_run(client, token_a, project["id"])
    _wait(client, run_id)

    headers = auth_headers(token_b)
    checks = [
        ("get", f"/api/v1/runs/{run_id}", None),
        ("get", f"/api/v1/runs/{run_id}/results", None),
        ("get", f"/api/v1/runs/{run_id}/events", None),
        ("post", f"/api/v1/runs/{run_id}/resume", None),
        ("post", f"/api/v1/runs/{run_id}/cancel", None),
        (
            "post",
            f"/api/v1/runs/{run_id}/stages/PROJECT_ANALYSIS/approve",
            {"comment": None},
        ),
    ]
    for method, url, payload in checks:
        response = getattr(client, method)(
            url, headers=headers, **({"json": payload} if payload else {})
        )
        assert response.status_code == 404, (url, response.text)


def test_run_creation_does_not_block_http(client: TestClient) -> None:
    token = _token(client)
    project = create_project(client, token)

    class FirstCallSlowProvider(FakeProvider):
        def complete(self, system_prompt, user_prompt, *, max_tokens):
            if not self.calls:
                time.sleep(1.0)
            return super().complete(system_prompt, user_prompt, max_tokens=max_tokens)

    client.app.dependency_overrides[get_llm_provider] = (
        lambda: FirstCallSlowProvider()
    )
    try:
        started = time.perf_counter()
        response = client.post(
            f"/api/v1/projects/{project['id']}/runs",
            json={"description": DESCRIPTION},
            headers=auth_headers(token),
        )
        elapsed = time.perf_counter() - started
    finally:
        client.app.dependency_overrides.pop(get_llm_provider, None)

    assert response.status_code == 202
    assert elapsed < 0.8, f"run creation blocked for {elapsed:.2f}s"
    _wait(client, response.json()["run_id"])


def test_startup_queues_pending_runs(client: TestClient) -> None:
    token = _token(client)
    project = create_project(client, token)
    me = client.get("/api/v1/auth/me", headers=auth_headers(token)).json()

    creation = create_run(project_id=project["id"], user_id=me["id"])
    with session_scope() as session:
        operations_repo.create_operation(
            session,
            request_key=f"test-start:{creation.run_id}",
            request_hash="test",
            run_id=creation.run_id,
            operation_type="START_RUN",
            baseline_state={"run_status": "PENDING"},
        )
    detail = _run(client, token, str(creation.run_id))
    assert detail["status"] == "PENDING"

    recover_and_queue(client.app.state.execution_manager)
    _wait(client, str(creation.run_id))

    detail = _run(client, token, str(creation.run_id))
    assert detail["status"] == "COMPLETED"
