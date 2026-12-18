"""Connection-bound fencing and ownership-generation tests."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

import pytest
from sqlalchemy import select, text

from backend.app.db.fencing import LeaseLost, UnfencedWrite, execution_fence
from backend.app.db.models import (
    AuditLog,
    BackgroundOperation,
    LlmUsageRecord,
    StageResult as StageResultRow,
    StageResultVersion,
    ValidationCheck,
    ValidationFinding,
    WorkflowArtifact,
    WorkflowRun,
    WorkflowStageExecution,
    WorkflowSubstageExecution,
)
from backend.app.db.repositories import events
from backend.app.db.repositories import llm
from backend.app.db.repositories import operations as operations_repo
from backend.app.db.repositories import projects as projects_repo
from backend.app.db.repositories import runs as runs_repo
from backend.app.db.session import get_engine, session_scope
from backend.app.services.run_locks import (
    acquire_operation_lease,
    acquire_run_execution,
)


def _make_run_and_operation() -> tuple[uuid.UUID, uuid.UUID]:
    suffix = uuid.uuid4()
    with session_scope() as session:
        user = projects_repo.get_or_create_user(
            session, email=f"fencing-{suffix}@example.com"
        )
        project = projects_repo.create_project(
            session, owner_id=user.id, name=f"Fencing {suffix}"
        )
        description = projects_repo.add_description(
            session,
            project_id=project.id,
            content="Fencing fixture.",
            created_by=user.id,
        )
        run = runs_repo.create_run(
            session,
            project_id=project.id,
            started_by=user.id,
            description_id=description.id,
            approval_mode="AUTOMATIC",
            config_snapshot={},
        )
        runs_repo.create_stage_executions(session, run)
        operation = operations_repo.create_operation(
            session,
            request_key=f"fencing:{suffix}",
            request_hash="fencing",
            run_id=run.id,
            operation_type="START_RUN",
            log_queued=False,
        )
        return run.id, operation.operation_id


def _acquire(run_id: uuid.UUID, operation_id: uuid.UUID):
    operation_lease = acquire_operation_lease(operation_id)
    assert operation_lease is not None
    with session_scope() as session:
        claim = operations_repo.claim_operation(session, operation_id)
    assert claim is not None
    run_lease = acquire_run_execution(
        run_id,
        operation_id=operation_id,
        operation_lock_generation=claim.lock_generation,
        execution_attempt=claim.execution_attempt,
    )
    assert run_lease is not None
    return operation_lease, claim, run_lease


def _event_count(run_id: uuid.UUID, event_type: str) -> int:
    with get_engine().connect() as connection:
        return int(
            connection.execute(
                text(
                    "select count(*) from results.workflow_events "
                    "where workflow_run_id = :run_id and event_type = :event_type"
                ),
                {"run_id": run_id, "event_type": event_type},
            ).scalar_one()
        )


def test_normal_fenced_write_commits() -> None:
    run_id, operation_id = _make_run_and_operation()
    operation_lease, _claim, run_lease = _acquire(run_id, operation_id)
    try:
        with execution_fence(run_lease, operation_lease=operation_lease):
            with session_scope() as session:
                assert session.execute(
                    text("select pg_backend_pid()")
                ).scalar_one() == run_lease.connection.execute(
                    text("select pg_backend_pid()")
                ).scalar_one()
                events.log_event(
                    session,
                    run_id=run_id,
                    event_type="FENCED_TEST",
                )
        assert _event_count(run_id, "FENCED_TEST") == 1
        with session_scope() as session:
            operation = operations_repo.get_operation(session, operation_id)
            assert operation is not None
            assert operation.run_lock_generation == run_lease.run_lock_generation
        with get_engine().connect() as connection:
            run_generation = connection.execute(
                text(
                    "select run_lock_generation from workflow.workflow_runs "
                    "where id = :run_id"
                ),
                {"run_id": run_id},
            ).scalar_one()
        assert run_generation == run_lease.run_lock_generation
    finally:
        run_lease.release()
        operation_lease.release()


def test_operation_lease_loss_rolls_back_fenced_write() -> None:
    run_id, operation_id = _make_run_and_operation()
    operation_lease, claim, run_lease = _acquire(run_id, operation_id)
    try:
        with session_scope() as session:
            session.execute(
                text(
                    "update workflow.background_operations "
                    "set lock_generation = lock_generation + 1 "
                    "where operation_id = :operation_id"
                ),
                {"operation_id": operation_id},
            )
        with pytest.raises(LeaseLost):
            with execution_fence(run_lease, operation_lease=operation_lease):
                with session_scope() as session:
                    events.log_event(
                        session,
                        run_id=run_id,
                        event_type="FENCED_LEASE_LOST",
                    )
        assert _event_count(run_id, "FENCED_LEASE_LOST") == 0
    finally:
        run_lease.release()
        operation_lease.release()


def test_operation_advisory_lease_loss_is_detected() -> None:
    run_id, operation_id = _make_run_and_operation()
    operation_lease, _claim, run_lease = _acquire(run_id, operation_id)
    try:
        operation_lease.connection.execute(
            text("select pg_advisory_unlock(hashtextextended(:key, 0))"),
            {"key": operation_lease.key},
        )
        operation_lease.connection.commit()
        with pytest.raises(LeaseLost):
            with execution_fence(
                run_lease, operation_lease=operation_lease
            ):
                with session_scope() as session:
                    events.log_event(
                        session,
                        run_id=run_id,
                        event_type="FENCED_OPERATION_LEASE_LOST",
                    )
        assert _event_count(run_id, "FENCED_OPERATION_LEASE_LOST") == 0
    finally:
        run_lease.release()
        operation_lease.release()


def test_run_lease_loss_is_detected_with_live_connection() -> None:
    run_id, operation_id = _make_run_and_operation()
    operation_lease, _claim, run_lease = _acquire(run_id, operation_id)
    try:
        run_lease.connection.execute(
            text("select pg_advisory_unlock(hashtextextended(:key, 0))"),
            {"key": str(run_id)},
        )
        run_lease.connection.commit()
        with pytest.raises(LeaseLost):
            with execution_fence(run_lease, operation_lease=operation_lease):
                with session_scope() as session:
                    events.log_event(
                        session,
                        run_id=run_id,
                        event_type="FENCED_RUN_LEASE_LOST",
                    )
        assert _event_count(run_id, "FENCED_RUN_LEASE_LOST") == 0
    finally:
        run_lease.release()
        operation_lease.release()


def test_stale_execution_attempt_is_rejected() -> None:
    run_id, operation_id = _make_run_and_operation()
    operation_lease, _claim, run_lease = _acquire(run_id, operation_id)
    try:
        with session_scope() as session:
            session.execute(
                text(
                    "update workflow.background_operations "
                    "set execution_attempt = execution_attempt + 1 "
                    "where operation_id = :operation_id"
                ),
                {"operation_id": operation_id},
            )
        with pytest.raises(LeaseLost):
            with execution_fence(run_lease, operation_lease=operation_lease):
                with session_scope() as session:
                    events.log_event(
                        session,
                        run_id=run_id,
                        event_type="FENCED_STALE_ATTEMPT",
                    )
        assert _event_count(run_id, "FENCED_STALE_ATTEMPT") == 0
    finally:
        run_lease.release()
        operation_lease.release()


def test_stale_run_generation_is_rejected() -> None:
    run_id, operation_id = _make_run_and_operation()
    operation_lease, _claim, run_lease = _acquire(run_id, operation_id)
    try:
        with session_scope() as session:
            session.execute(
                text(
                    "update workflow.workflow_runs "
                    "set run_lock_generation = run_lock_generation + 1 "
                    "where id = :run_id"
                ),
                {"run_id": run_id},
            )
        with pytest.raises(LeaseLost):
            with execution_fence(run_lease, operation_lease=operation_lease):
                with session_scope() as session:
                    events.log_event(
                        session,
                        run_id=run_id,
                        event_type="FENCED_STALE_RUN_GENERATION",
                    )
        assert _event_count(run_id, "FENCED_STALE_RUN_GENERATION") == 0
    finally:
        run_lease.release()
        operation_lease.release()


def test_stale_worker_after_ownership_transfer_is_rejected() -> None:
    run_id, operation_id = _make_run_and_operation()
    old_operation_lease, old_claim, old_run_lease = _acquire(run_id, operation_id)
    new_operation_lease = None
    new_run_lease = None
    try:
        # Simulate the old worker losing both advisory locks while its process
        # is still alive, then a new worker claiming the same operation.
        for lease in (old_operation_lease, old_run_lease):
            lease.connection.execute(
                text("select pg_advisory_unlock(hashtextextended(:key, 0))"),
                {"key": lease.key},
            )
            lease.connection.commit()
        with session_scope() as session:
            operations_repo.mark_retry(
                session,
                operation_id,
                "Simulated worker crash.",
                delay_seconds=0,
                lock_generation=old_claim.lock_generation,
            )

        new_operation_lease, new_claim, new_run_lease = _acquire(
            run_id, operation_id
        )
        assert new_claim.lock_generation > old_claim.lock_generation
        assert (
            new_run_lease.run_lock_generation
            > old_run_lease.run_lock_generation
        )

        with execution_fence(
            new_run_lease, operation_lease=new_operation_lease
        ):
            with session_scope() as session:
                events.log_event(
                    session,
                    run_id=run_id,
                    event_type="FENCED_NEW_OWNER",
                )
        assert _event_count(run_id, "FENCED_NEW_OWNER") == 1

        # The old worker wakes up and must not overwrite the new owner's state.
        with pytest.raises(LeaseLost):
            with execution_fence(
                old_run_lease, operation_lease=old_operation_lease
            ):
                with session_scope() as session:
                    events.log_event(
                        session,
                        run_id=run_id,
                        event_type="FENCED_STALE_WORKER",
                    )
        assert _event_count(run_id, "FENCED_STALE_WORKER") == 0
    finally:
        if new_run_lease is not None:
            new_run_lease.release()
        if new_operation_lease is not None:
            new_operation_lease.release()
        old_run_lease.release()
        old_operation_lease.release()


def test_fenced_session_covers_all_critical_tables() -> None:
    run_id, operation_id = _make_run_and_operation()
    operation_lease, claim, run_lease = _acquire(run_id, operation_id)
    ids: dict[str, uuid.UUID] = {}
    try:
        with execution_fence(run_lease, operation_lease=operation_lease):
            with session_scope(require_fence=True) as session:
                run = session.get(WorkflowRun, run_id)
                operation = session.get(BackgroundOperation, operation_id)
                stage = session.scalar(
                    select(WorkflowStageExecution)
                    .where(WorkflowStageExecution.workflow_run_id == run_id)
                    .order_by(WorkflowStageExecution.execution_order)
                )
                assert run is not None
                assert operation is not None
                assert stage is not None

                now = datetime.now(timezone.utc)
                run.pause_reason = "FENCED_RUN"
                run.heartbeat_at = now
                operation.last_error = "FENCED_OPERATION"
                operation.action_heartbeat_at = now
                stage.approval_comment = "FENCED_STAGE"
                stage.updated_at = now
                session.flush()

                substage = WorkflowSubstageExecution(
                    stage_execution_id=stage.id,
                    substage_key="ANALYSIS",
                    execution_revision=stage.execution_revision,
                    attempt_number=1,
                    status="COMPLETED",
                    operation_id=operation_id,
                    execution_attempt=claim.execution_attempt,
                )
                session.add(substage)
                session.flush()

                result = StageResultRow(stage_execution_id=stage.id)
                session.add(result)
                session.flush()

                version = StageResultVersion(
                    stage_result_id=result.id,
                    stage_execution_id=stage.id,
                    version=1,
                    content={"analysis": {"summary": "fenced"}},
                    schema_version="2.0",
                    author_type="LLM",
                    source_substage_execution_id=substage.id,
                    source_operation_id=operation_id,
                )
                session.add(version)
                session.flush()
                result.current_version_id = version.id

                check = ValidationCheck(
                    substage_execution_id=substage.id,
                    area="COMPLETENESS",
                    status="CLEAR",
                    details="fenced",
                )
                finding = ValidationFinding(
                    substage_execution_id=substage.id,
                    severity="INFO",
                    finding_type="COVERAGE",
                    message="fenced",
                )
                session.add_all([check, finding])

                model = llm.get_or_create_model(
                    session,
                    provider="fake",
                    identifier="fake-fenced-coverage",
                )
                usage = LlmUsageRecord(
                    workflow_run_id=run_id,
                    substage_execution_id=substage.id,
                    model_id=model.id,
                    request_status="SUCCESS",
                    attempt_number=1,
                    request_sent=True,
                )
                artifact = WorkflowArtifact(
                    workflow_run_id=run_id,
                    substage_execution_id=substage.id,
                    artifact_type="GENERATION_CANDIDATE",
                    content={"generated": "fenced"},
                    retention_mode=run.retention_mode,
                )
                recovery_artifact = WorkflowArtifact(
                    workflow_run_id=run_id,
                    artifact_type="RECOVERY_CONTEXT",
                    content={"stage_key": stage.stage_key},
                    retention_mode=run.retention_mode,
                )
                audit = AuditLog(
                    action="FENCED_TABLE_COVERAGE",
                    details={"operation_id": str(operation_id)},
                    user_id=run.started_by,
                )
                session.add_all(
                    [usage, artifact, recovery_artifact, audit]
                )
                events.log_event(
                    session,
                    run_id=run_id,
                    event_type="FENCED_TABLE_COVERAGE",
                )
                session.flush()

                ids = {
                    "stage": stage.id,
                    "substage": substage.id,
                    "result": result.id,
                    "version": version.id,
                    "check": check.id,
                    "finding": finding.id,
                    "usage": usage.id,
                    "artifact": artifact.id,
                    "recovery": recovery_artifact.id,
                    "audit": audit.id,
                }

        with session_scope() as session:
            run = session.get(WorkflowRun, run_id)
            operation = session.get(BackgroundOperation, operation_id)
            stage = session.get(WorkflowStageExecution, ids["stage"])
            assert run is not None and run.pause_reason == "FENCED_RUN"
            assert operation is not None and operation.last_error == "FENCED_OPERATION"
            assert stage is not None and stage.approval_comment == "FENCED_STAGE"
            assert session.get(
                WorkflowSubstageExecution, ids["substage"]
            ) is not None
            result = session.get(StageResultRow, ids["result"])
            assert result is not None
            assert result.current_version_id == ids["version"]
            assert session.get(StageResultVersion, ids["version"]) is not None
            assert session.get(ValidationCheck, ids["check"]) is not None
            assert session.get(ValidationFinding, ids["finding"]) is not None
            assert session.get(LlmUsageRecord, ids["usage"]) is not None
            assert session.get(WorkflowArtifact, ids["artifact"]) is not None
            assert session.get(WorkflowArtifact, ids["recovery"]) is not None
            assert session.get(AuditLog, ids["audit"]) is not None
        assert _event_count(run_id, "FENCED_TABLE_COVERAGE") == 1
    finally:
        run_lease.release()
        operation_lease.release()


def test_unfenced_write_requires_explicit_fence() -> None:
    with pytest.raises(UnfencedWrite):
        with session_scope(require_fence=True):
            pass


def test_fenced_transaction_rolls_back_on_late_failure() -> None:
    run_id, operation_id = _make_run_and_operation()
    operation_lease, _claim, run_lease = _acquire(run_id, operation_id)
    try:
        with pytest.raises(RuntimeError):
            with execution_fence(run_lease, operation_lease=operation_lease):
                with session_scope() as session:
                    events.log_event(
                        session,
                        run_id=run_id,
                        event_type="FENCED_ROLLBACK",
                    )
                    raise RuntimeError("late failure")
        assert _event_count(run_id, "FENCED_ROLLBACK") == 0
    finally:
        run_lease.release()
        operation_lease.release()
