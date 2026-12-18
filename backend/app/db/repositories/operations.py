"""Durable background operation state and retry bookkeeping."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy import case, select, update
from sqlalchemy.orm import Session

from ..models import BackgroundOperation, WorkflowEvent
from . import events

OPERATION_TYPES = {
    "START_RUN",
    "RESUME_RUN",
    "EDIT_STAGE",
    "REGENERATE_STAGE",
}
ACTIVE_STATUSES = {"QUEUED", "RUNNING", "RECOVERY_REQUIRED"}


@dataclass(frozen=True)
class ClaimResult:
    lock_generation: int
    execution_attempt: int


def _now() -> datetime:
    return datetime.now(timezone.utc)


def create_operation(
    session: Session,
    *,
    operation_id: uuid.UUID | None = None,
    request_key: str,
    request_hash: str,
    run_id: uuid.UUID,
    operation_type: str,
    stage_key: str | None = None,
    expected_revision: int | None = None,
    baseline_state: dict | None = None,
    payload: dict | None = None,
    log_queued: bool = True,
) -> BackgroundOperation:
    if operation_type not in OPERATION_TYPES:
        raise ValueError(f"Unsupported operation type: {operation_type}")
    operation = BackgroundOperation(
        operation_id=operation_id or uuid.uuid4(),
        request_key=request_key,
        request_hash=request_hash,
        run_id=run_id,
        operation_type=operation_type,
        stage_key=stage_key,
        expected_revision=expected_revision,
        baseline_state=baseline_state or {},
        payload=payload,
        status="QUEUED",
    )
    session.add(operation)
    session.flush()
    if log_queued:
        events.log_event(
            session,
            run_id=run_id,
            event_type=events.RUN_QUEUED,
            description=operation_type,
            metadata={
                "operation_id": str(operation.operation_id),
                "operation_type": operation_type,
                "stage_key": stage_key,
                "revision": expected_revision,
            },
        )
    return operation


def get_operation(
    session: Session, operation_id: uuid.UUID
) -> BackgroundOperation | None:
    return session.get(BackgroundOperation, operation_id)


def get_by_request_key(
    session: Session, request_key: str
) -> BackgroundOperation | None:
    return session.scalar(
        select(BackgroundOperation).where(
            BackgroundOperation.request_key == request_key
        )
    )


def active_for_run(
    session: Session, run_id: uuid.UUID
) -> BackgroundOperation | None:
    return session.scalar(
        select(BackgroundOperation).where(
            BackgroundOperation.run_id == run_id,
            BackgroundOperation.status.in_(ACTIVE_STATUSES),
        )
    )


def claim_operation(
    session: Session, operation_id: uuid.UUID
) -> ClaimResult | None:
    """Atomically move QUEUED -> RUNNING and start a new execution generation."""
    row = session.execute(
        update(BackgroundOperation)
        .where(
            BackgroundOperation.operation_id == operation_id,
            BackgroundOperation.status == "QUEUED",
        )
        .values(
            status="RUNNING",
            started_at=_now(),
            lock_generation=BackgroundOperation.lock_generation + 1,
            execution_attempt=case(
                (
                    BackgroundOperation.lock_generation == 0,
                    BackgroundOperation.execution_attempt,
                ),
                else_=BackgroundOperation.execution_attempt + 1,
            ),
            action_finished_at=None,
            action_outcome=None,
            action_lock_generation=None,
            action_execution_attempt=None,
            action_run_lock_generation=None,
            action_heartbeat_at=None,
        )
        .returning(
            BackgroundOperation.lock_generation,
            BackgroundOperation.execution_attempt,
        )
    ).one_or_none()
    if row is None:
        return None
    return ClaimResult(lock_generation=int(row[0]), execution_attempt=int(row[1]))


def _ownership_conditions(
    operation_id: uuid.UUID,
    *,
    lock_generation: int | None,
    execution_attempt: int | None,
) -> list:
    conditions = [
        BackgroundOperation.operation_id == operation_id,
    ]
    if lock_generation is not None:
        conditions.append(BackgroundOperation.lock_generation == lock_generation)
    if execution_attempt is not None:
        conditions.append(BackgroundOperation.execution_attempt == execution_attempt)
    return conditions


def _refresh_operation(
    session: Session, operation: BackgroundOperation
) -> BackgroundOperation:
    session.expire(operation)
    refreshed = session.get(BackgroundOperation, operation.operation_id)
    assert refreshed is not None
    return refreshed


def mark_succeeded(
    session: Session,
    operation_id: uuid.UUID,
    *,
    lock_generation: int | None = None,
    execution_attempt: int | None = None,
) -> bool:
    conditions = [
        BackgroundOperation.operation_id == operation_id,
        BackgroundOperation.status == "RUNNING",
    ]
    if lock_generation is not None:
        conditions.append(BackgroundOperation.lock_generation == lock_generation)
    if execution_attempt is not None:
        conditions.append(BackgroundOperation.execution_attempt == execution_attempt)
    result = session.execute(
        update(BackgroundOperation)
        .where(*conditions)
        .values(
            status="SUCCEEDED",
            finished_at=_now(),
            next_attempt_at=None,
            last_error=None,
        )
    )
    return bool(result.rowcount)


def mark_failed(
    session: Session,
    operation_id: uuid.UUID,
    error: str,
    *,
    event_type: str = events.RUN_QUEUE_FAILED,
    log_event: bool = True,
    lock_generation: int | None = None,
    execution_attempt: int | None = None,
) -> BackgroundOperation | None:
    operation = get_operation(session, operation_id)
    if operation is None:
        return None
    conditions = _ownership_conditions(
        operation_id,
        lock_generation=lock_generation,
        execution_attempt=execution_attempt,
    )
    conditions.append(
        BackgroundOperation.status.in_(("QUEUED", "RUNNING"))
    )
    result = session.execute(
        update(BackgroundOperation)
        .where(*conditions)
        .values(
            status="FAILED",
            finished_at=_now(),
            next_attempt_at=None,
            last_error=error[:4000],
        )
    )
    if not result.rowcount:
        return None
    session.flush()
    operation = _refresh_operation(session, operation)
    if log_event:
        events.log_event(
            session,
            run_id=operation.run_id,
            event_type=event_type,
            description=error[:2000],
            metadata={
                "operation_id": str(operation.operation_id),
                "operation_type": operation.operation_type,
                "stage_key": operation.stage_key,
                "attempts": operation.attempts,
                "lock_generation": operation.lock_generation,
                "execution_attempt": operation.execution_attempt,
            },
        )
    return operation


def mark_retry(
    session: Session,
    operation_id: uuid.UUID,
    error: str,
    *,
    delay_seconds: float,
    event_type: str = events.RUN_QUEUE_RETRY,
    log_event: bool = True,
    lock_generation: int | None = None,
    execution_attempt: int | None = None,
) -> BackgroundOperation | None:
    operation = get_operation(session, operation_id)
    if operation is None:
        return None
    conditions = _ownership_conditions(
        operation_id,
        lock_generation=lock_generation,
        execution_attempt=execution_attempt,
    )
    conditions.append(
        BackgroundOperation.status.in_(("QUEUED", "RUNNING"))
    )
    next_attempt_at = _now() + timedelta(seconds=max(0.0, delay_seconds))
    next_attempt = operation.attempts + 1
    result = session.execute(
        update(BackgroundOperation)
        .where(*conditions)
        .values(
            status="QUEUED",
            attempts=BackgroundOperation.attempts + 1,
            next_attempt_at=next_attempt_at,
            last_error=error[:4000],
            finished_at=None,
        )
    )
    if not result.rowcount:
        return None
    session.flush()
    operation = _refresh_operation(session, operation)
    if not log_event:
        return operation
    events.log_event(
        session,
        run_id=operation.run_id,
        event_type=event_type,
        description=error[:2000],
        metadata={
            "operation_id": str(operation.operation_id),
            "operation_type": operation.operation_type,
            "stage_key": operation.stage_key,
            "attempt": next_attempt,
            "next_attempt_at": next_attempt_at.isoformat(),
            "lock_generation": operation.lock_generation,
            "execution_attempt": operation.execution_attempt,
        },
    )
    return operation


def mark_recovery_required(
    session: Session,
    operation_id: uuid.UUID,
    reason: str,
    *,
    lock_generation: int | None = None,
    execution_attempt: int | None = None,
) -> BackgroundOperation | None:
    operation = get_operation(session, operation_id)
    if operation is None:
        return None
    conditions = _ownership_conditions(
        operation_id,
        lock_generation=lock_generation,
        execution_attempt=execution_attempt,
    )
    conditions.append(BackgroundOperation.status == "RUNNING")
    result = session.execute(
        update(BackgroundOperation)
        .where(*conditions)
        .values(
            status="RECOVERY_REQUIRED",
            finished_at=_now(),
            next_attempt_at=None,
            last_error=reason[:4000],
        )
    )
    if not result.rowcount:
        return None
    session.flush()
    operation = _refresh_operation(session, operation)
    events.log_event(
        session,
        run_id=operation.run_id,
        event_type=events.RUN_RECOVERY_REQUIRED,
        description=reason[:2000],
        metadata={
            "operation_id": str(operation.operation_id),
            "operation_type": operation.operation_type,
            "stage_key": operation.stage_key,
            "lock_generation": operation.lock_generation,
            "execution_attempt": operation.execution_attempt,
        },
    )
    return operation


def due_operations(
    session: Session, *, limit: int = 50
) -> list[BackgroundOperation]:
    now = _now()
    return list(
        session.scalars(
            select(BackgroundOperation)
            .where(
                BackgroundOperation.status.in_(("QUEUED", "RUNNING")),
                (
                    BackgroundOperation.next_attempt_at.is_(None)
                    | (BackgroundOperation.next_attempt_at <= now)
                ),
            )
            .order_by(BackgroundOperation.created_at)
            .limit(limit)
        )
    )


def has_result_persisted(
    session: Session,
    operation_id: uuid.UUID,
    *,
    execution_attempt: int | None = None,
    revision: int | None = None,
) -> bool:
    operation = get_operation(session, operation_id)
    if operation is None:
        return False
    # Scan only this run's persisted-result events. A global limit would let
    # unrelated background runs push a genuinely persisted result out of the
    # window and force a false RECOVERY_REQUIRED.
    rows = session.scalars(
        select(WorkflowEvent)
        .where(
            WorkflowEvent.workflow_run_id == operation.run_id,
            WorkflowEvent.event_type == events.RESULT_PERSISTED,
        )
        .order_by(WorkflowEvent.created_at.desc())
    )
    target = str(operation_id)
    for event in rows:
        metadata = event.metadata_ or {}
        if str(metadata.get("operation_id")) != target:
            continue
        if execution_attempt is not None and str(
            metadata.get("execution_attempt")
        ) != str(execution_attempt):
            continue
        if revision is not None and str(metadata.get("revision")) != str(revision):
            continue
        return True
    return False
