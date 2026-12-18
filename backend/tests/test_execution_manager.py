"""ExecutionManager, operation lifecycle, leases and idempotency tests."""

from __future__ import annotations

import concurrent.futures
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from backend.app.db.models import WorkflowRun, WorkflowSubstageExecution
from backend.app.db.repositories import events
from backend.app.db.repositories import operations as operations_repo
from backend.app.db.session import session_scope
from backend.app.llm.fake_provider import FakeProvider
from backend.app.services.execution_manager import ExecutionManager
from backend.app.services.recovery_service import cancel_run
from backend.app.services.run_locks import acquire_run_lease
from backend.app.services.run_service import create_run
from backend.tests.api_helpers import (
    auth_headers,
    create_project,
    login_user,
    register_user,
)


def _token(client: TestClient, email: str = "manager@example.com") -> str:
    register_user(client, email=email)
    return login_user(client, email=email)["access_token"]


def _run_and_operation(
    client: TestClient,
    *,
    operation_type: str = "EDIT_STAGE",
    stage_key: str | None = "PROJECT_ANALYSIS",
    payload: dict | None = None,
) -> tuple[uuid.UUID, uuid.UUID, str]:
    token = _token(client)
    project = create_project(client, token, name=f"Manager {uuid.uuid4()}")
    me = client.get("/api/v1/auth/me", headers=auth_headers(token)).json()
    creation = create_run(project_id=project["id"], user_id=me["id"])
    request_key = f"test:{operation_type}:{creation.run_id}:{uuid.uuid4()}"
    with session_scope() as session:
        operation = operations_repo.create_operation(
            session,
            request_key=request_key,
            request_hash="test",
            run_id=creation.run_id,
            operation_type=operation_type,
            stage_key=stage_key,
            expected_revision=1,
            baseline_state={"run_status": "PENDING"},
            payload=payload,
        )
        operation_id = operation.operation_id
    return token, creation.run_id, operation_id


def _operation(operation_id: uuid.UUID):
    with session_scope() as session:
        return operations_repo.get_operation(session, operation_id)


def _manager(**kwargs) -> ExecutionManager:
    return ExecutionManager(
        max_workers=2,
        provider_factory=lambda: FakeProvider(),
        base_delay_seconds=0,
        **kwargs,
    )


def test_run_lease_owns_real_connection_and_rejects_after_release(
    client: TestClient,
) -> None:
    token, run_id, _ = _run_and_operation(client)
    lease = acquire_run_lease(run_id)
    assert lease is not None
    try:
        lease.assert_valid_for(run_id)
        assert acquire_run_lease(run_id) is None
    finally:
        lease.release()
    assert not lease.is_valid()
    with pytest.raises(RuntimeError):
        lease.assert_valid_for(run_id)


def test_duplicate_submit_is_idempotent_and_runs_once(client: TestClient) -> None:
    _, run_id, operation_id = _run_and_operation(client)
    manager = _manager()
    started = threading.Event()
    release = threading.Event()
    calls = []

    def action(_lease):
        calls.append("run")
        started.set()
        assert release.wait(5)
        return "done"

    first = manager.submit(operation_id, run_id, action)
    assert first.accepted
    assert started.wait(5)
    second = manager.submit(operation_id, run_id, action)
    assert not second.accepted
    assert second.reason == "already_running"
    release.set()
    assert manager.wait(run_id, timeout=5)
    assert calls == ["run"]
    assert _operation(operation_id).status == "SUCCEEDED"
    manager.shutdown(wait_for=True)


def test_runbusy_plans_retry_without_failing_operation_or_future(client: TestClient) -> None:
    _, run_id, operation_id = _run_and_operation(
        client, operation_type="START_RUN", stage_key=None
    )
    lease = acquire_run_lease(run_id)
    assert lease is not None
    manager = _manager()
    called = []
    try:
        result = manager.submit(
            operation_id,
            run_id,
            lambda _lease: called.append("should-not-run"),
        )
        assert result.accepted
        assert manager.wait(run_id, timeout=5)
        assert called == []
        operation = _operation(operation_id)
        assert operation.status == "QUEUED"
        assert operation.attempts == 1
        # The manager's future completed without an exception.
        assert result.future is not None and result.future.exception() is None
    finally:
        lease.release()
    manager.reconcile_once()
    deadline = time.time() + 5
    while time.time() < deadline:
        if _operation(operation_id).status == "SUCCEEDED":
            break
        time.sleep(0.05)
    assert _operation(operation_id).status == "SUCCEEDED"
    manager.shutdown(wait_for=True)


def test_runtime_error_marks_operation_failed(client: TestClient) -> None:
    _, run_id, operation_id = _run_and_operation(client)
    manager = _manager()
    result = manager.submit(
        operation_id,
        run_id,
        lambda _lease: (_ for _ in ()).throw(RuntimeError("boom")),
    )
    assert result.accepted
    with pytest.raises(RuntimeError):
        result.future.result(timeout=5)  # type: ignore[union-attr]
    assert _operation(operation_id).status == "FAILED"
    manager.shutdown(wait_for=True)


@pytest.mark.parametrize("error", [KeyboardInterrupt(), SystemExit(2)])
def test_process_base_exceptions_do_not_mark_failed(
    client: TestClient, error: BaseException
) -> None:
    _, run_id, operation_id = _run_and_operation(client)
    manager = _manager()

    def action(_lease):
        raise error

    result = manager.submit(operation_id, run_id, action)
    assert result.accepted
    with pytest.raises(type(error)):
        result.future.result(timeout=5)  # type: ignore[union-attr]
    # The wrapper must not treat BaseException as an ordinary business failure.
    assert _operation(operation_id).status == "RUNNING"
    manager.shutdown(wait_for=True)


@pytest.mark.parametrize(
    "error",
    [concurrent.futures.CancelledError()],
)
def test_cancelled_error_does_not_mark_failed(
    client: TestClient, error: BaseException
) -> None:
    _, run_id, operation_id = _run_and_operation(client)
    manager = _manager()
    result = manager.submit(
        operation_id,
        run_id,
        lambda _lease: (_ for _ in ()).throw(error),
    )
    assert result.accepted
    assert manager.wait(run_id, timeout=5)
    assert _operation(operation_id).status == "QUEUED"
    assert result.future is not None and result.future.exception() is None
    manager.shutdown(wait_for=True)


def test_cancelled_future_is_not_treated_as_success(client: TestClient) -> None:
    _, run_id, operation_id = _run_and_operation(client)
    manager = _manager()
    future = concurrent.futures.Future()
    future.cancel()
    manager._on_done(operation_id, future)  # type: ignore[attr-defined]
    assert _operation(operation_id).status == "QUEUED"
    manager.shutdown(wait_for=True)


def test_retry_limit_fails_operation_under_lock(client: TestClient) -> None:
    _, run_id, operation_id = _run_and_operation(client)
    with session_scope() as session:
        operation = operations_repo.get_operation(session, operation_id)
        assert operation is not None
        operation.attempts = 5
        operation.next_attempt_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    manager = _manager(max_attempts=5)
    manager.reconcile_once()
    operation = _operation(operation_id)
    assert operation.status == "FAILED"
    assert "retry limit" in (operation.last_error or "")
    manager.shutdown(wait_for=True)


def test_queued_operation_does_not_turn_a_cancelled_run_into_failed(
    client: TestClient,
) -> None:
    _, run_id, operation_id = _run_and_operation(
        client, operation_type="START_RUN", stage_key=None
    )
    cancel_run(run_id)
    manager = _manager()
    manager.reconcile_once()
    deadline = time.time() + 5
    while time.time() < deadline:
        if _operation(operation_id).status == "FAILED":
            break
        time.sleep(0.05)
    with session_scope() as session:
        run = session.get(WorkflowRun, run_id)
        assert run is not None
        assert run.status == "CANCELLED"
        assert run.completed_at is not None
        assert run.error_message is None
    assert _operation(operation_id).status == "FAILED"
    manager.shutdown(wait_for=True)


def test_old_pending_without_operation_is_not_run(client: TestClient) -> None:
    token = _token(client, email="old-pending@example.com")
    project = create_project(client, token, name="Old pending")
    me = client.get("/api/v1/auth/me", headers=auth_headers(token)).json()
    creation = create_run(project_id=project["id"], user_id=me["id"])
    manager = _manager()
    manager.reconcile_once()
    with session_scope() as session:
        run = session.get(WorkflowRun, creation.run_id)
        assert run is not None
        assert run.status == "PENDING"
        assert operations_repo.active_for_run(session, creation.run_id) is None
    manager.shutdown(wait_for=True)


def test_provider_call_checkpoints_keep_each_attempt_history(client: TestClient) -> None:
    token, run_id, operation_id = _run_and_operation(
        client, operation_type="START_RUN", stage_key=None
    )
    with session_scope() as session:
        run = session.get(WorkflowRun, run_id)
        assert run is not None
        stage = run.workflow_stage_executions[0]
        from backend.app.db.repositories import substages
        from backend.workflow_engine import SubstageEvent

        first = substages.apply_event(
            session,
            run_id=run_id,
            stage_execution=stage,
            event=SubstageEvent(
                stage_id=stage.stage_key,  # type: ignore[arg-type]
                substage="analysis",
                attempt_number=1,
                status="response_received",
                occurred_at=datetime.now(timezone.utc),
                response_text="first response",
                operation_id=operation_id,
            ),
            model_id=None,  # type: ignore[arg-type]
        )
        second = substages.apply_event(
            session,
            run_id=run_id,
            stage_execution=stage,
            event=SubstageEvent(
                stage_id=stage.stage_key,  # type: ignore[arg-type]
                substage="analysis",
                attempt_number=2,
                status="response_received",
                occurred_at=datetime.now(timezone.utc),
                response_text="second response",
                operation_id=operation_id,
            ),
            model_id=None,  # type: ignore[arg-type]
        )
        assert first.id != second.id
        assert first.raw_response == "first response"
        assert second.raw_response == "second response"
        assert first.operation_id == second.operation_id == operation_id


def test_orphaned_running_operation_without_persisted_result_needs_recovery(
    client: TestClient,
) -> None:
    _, run_id, operation_id = _run_and_operation(
        client, operation_type="START_RUN", stage_key=None
    )
    with session_scope() as session:
        operation = operations_repo.get_operation(session, operation_id)
        assert operation is not None
        operation.status = "RUNNING"
        operation.started_at = datetime.now(timezone.utc)
    manager = _manager()
    manager.reconcile_once()
    operation = _operation(operation_id)
    assert operation.status == "RECOVERY_REQUIRED"
    manager.shutdown(wait_for=True)


def test_orphaned_running_operation_with_persisted_result_succeeds(
    client: TestClient,
) -> None:
    _, run_id, operation_id = _run_and_operation(
        client, operation_type="START_RUN", stage_key=None
    )
    with session_scope() as session:
        operation = operations_repo.get_operation(session, operation_id)
        assert operation is not None
        operation.status = "RUNNING"
        operation.started_at = datetime.now(timezone.utc)
        from backend.app.db.repositories import events

        events.log_event(
            session,
            run_id=run_id,
            event_type=events.RESULT_PERSISTED,
            metadata={
                "operation_id": str(operation_id),
                "revision": 1,
                "execution_attempt": 1,
            },
        )
    manager = _manager()
    manager.reconcile_once()
    assert _operation(operation_id).status == "SUCCEEDED"
    manager.shutdown(wait_for=True)


def test_persisted_result_is_found_after_unrelated_event_volume(
    client: TestClient,
) -> None:
    token, run_id, operation_id = _run_and_operation(
        client, operation_type="START_RUN", stage_key=None
    )
    project = create_project(client, token, name=f"Other {uuid.uuid4()}")
    me = client.get("/api/v1/auth/me", headers=auth_headers(token)).json()
    other = create_run(project_id=project["id"], user_id=me["id"])
    with session_scope() as session:
        operation = operations_repo.get_operation(session, operation_id)
        assert operation is not None
        operation.status = "RUNNING"
        operation.started_at = datetime.now(timezone.utc)
        events.log_event(
            session,
            run_id=run_id,
            event_type=events.RESULT_PERSISTED,
            metadata={
                "operation_id": str(operation_id),
                "revision": 1,
                "execution_attempt": 1,
            },
        )
        # Push the matched event far outside any global "latest N" window.
        for _ in range(120):
            events.log_event(
                session,
                run_id=other.run_id,
                event_type=events.RESULT_PERSISTED,
                metadata={"operation_id": str(uuid.uuid4())},
            )
    manager = _manager()
    manager.reconcile_once()
    assert _operation(operation_id).status == "SUCCEEDED"
    manager.shutdown(wait_for=True)


def test_start_idempotency_key_returns_same_run_and_payload_conflict(
    client: TestClient,
) -> None:
    token = _token(client, email="idempotency@example.com")
    project = create_project(client, token, name="Idempotent")
    headers = {**auth_headers(token), "Idempotency-Key": "fixed-key-1"}
    body = {"approval_mode": "AUTOMATIC", "description": "idempotent run"}
    first = client.post(f"/api/v1/projects/{project['id']}/runs", json=body, headers=headers)
    assert first.status_code == 202, first.text
    second = client.post(f"/api/v1/projects/{project['id']}/runs", json=body, headers=headers)
    assert second.status_code == 202, second.text
    assert first.json()["run_id"] == second.json()["run_id"]
    assert first.json()["operation_id"] == second.json()["operation_id"]
    assert client.app.state.execution_manager.wait(
        uuid.UUID(first.json()["run_id"]), timeout=20
    )
    after_terminal = client.post(
        f"/api/v1/projects/{project['id']}/runs",
        json=body,
        headers=headers,
    )
    assert after_terminal.status_code == 202, after_terminal.text
    assert after_terminal.json()["run_id"] == first.json()["run_id"]
    assert after_terminal.json()["operation_id"] == first.json()["operation_id"]
    conflict = client.post(
        f"/api/v1/projects/{project['id']}/runs",
        json={**body, "approval_mode": "MANUAL"},
        headers=headers,
    )
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "idempotency_conflict"


def test_start_requires_idempotency_key(client: TestClient) -> None:
    token = _token(client, email="missing-key@example.com")
    project = create_project(client, token, name="Missing key")
    headers = {"Authorization": f"Bearer {token}"}
    response = client.post(
        f"/api/v1/projects/{project['id']}/runs",
        json={"approval_mode": "AUTOMATIC"},
        headers=headers,
    )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "idempotency_key_required"
